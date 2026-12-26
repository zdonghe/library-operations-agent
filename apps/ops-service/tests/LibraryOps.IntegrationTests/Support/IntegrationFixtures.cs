using System.Collections.Concurrent;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using LibraryOps.Application;
using LibraryOps.Infrastructure;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Testcontainers.MsSql;

namespace LibraryOps.IntegrationTests.Support;

/// <summary>
/// One shared xUnit collection fixture for all integration tests: a local SQL Server
/// Testcontainer and a real ops-service process (Kestrel) on a loopback port backed by a
/// dedicated test database. Service-level tests create their own isolated database inside
/// the same container.
/// </summary>
public sealed class IntegrationEnvironment : IAsyncLifetime
{
    private readonly ConcurrentQueue<string> _stdout = new();
    private readonly ConcurrentQueue<string> _stderr = new();
    private MsSqlContainer? _container;
    private Process? _process;
    private TestDatabase? _apiDatabase;

    public string SqlConnectionString => _container?.GetConnectionString()
        ?? throw new InvalidOperationException("Integration environment is not initialized.");

    public string BaseUrl { get; private set; } = string.Empty;

    public async Task InitializeAsync()
    {
        EnsureContainerHostOverrideForWslDockerEngine();

        var builder = new MsSqlBuilder("mcr.microsoft.com/mssql/server:2022-latest")
            .WithPassword("LocalOnly_Test_2026!")
            .WithCleanUp(true);
        _container = builder.Build();
        await _container.StartAsync();

        try
        {
            _apiDatabase = await TestDatabase.CreateAsync(SqlConnectionString);
            await StartApiProcessAsync(_apiDatabase.ConnectionString);
        }
        catch
        {
            await DisposeAsync();
            throw;
        }
    }

    public async Task DisposeAsync()
    {
        if (_process is not null)
        {
            try
            {
                if (!_process.HasExited)
                {
                    _process.Kill(entireProcessTree: true);
                    await _process.WaitForExitAsync();
                }
            }
            catch (InvalidOperationException)
            {
                // Already exited.
            }

            _process.Dispose();
            _process = null;
        }

        if (_apiDatabase is not null)
        {
            await _apiDatabase.DisposeAsync();
            _apiDatabase = null;
        }

        if (_container is not null)
        {
            await _container.DisposeAsync();
            _container = null;
        }
    }

    /// <summary>
    /// Workstation-only workaround: this Windows machine runs the Docker engine inside
    /// WSL2 and Windows can only reach containers through the WSL address, not through
    /// Docker Desktop's localhost relay. Standard Docker Desktop or Linux CI needs no
    /// override; tests then keep Testcontainers' default host.
    /// </summary>
    private static void EnsureContainerHostOverrideForWslDockerEngine()
    {
        if (!OperatingSystem.IsWindows() ||
            !string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("TESTCONTAINERS_HOST_OVERRIDE")) ||
            string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("DOCKER_HOST")))
        {
            return;
        }

        try
        {
            var startInfo = new ProcessStartInfo
            {
                FileName = "wsl",
                RedirectStandardOutput = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            foreach (var arg in new[] { "-d", "Ubuntu", "--", "hostname", "-I" })
            {
                startInfo.ArgumentList.Add(arg);
            }

            using var process = Process.Start(startInfo);
            if (process is null)
            {
                return;
            }

            var output = process.StandardOutput.ReadToEnd().Trim();
            process.WaitForExit(5000);
            var address = output.Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault();
            if (!string.IsNullOrWhiteSpace(address))
            {
                Environment.SetEnvironmentVariable("TESTCONTAINERS_HOST_OVERRIDE", address);
            }
        }
        catch (Exception)
        {
            // Best effort only; standard Docker environments do not need this.
        }
    }

    private async Task StartApiProcessAsync(string databaseConnectionString)
    {
        BaseUrl = $"http://127.0.0.1:{GetFreePort()}";

        var serviceRoot = FindServiceRoot();
        var configuration = AppContext.BaseDirectory.Contains($"{Path.DirectorySeparatorChar}Release{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase)
            ? "Release"
            : "Debug";
        var apiDll = Path.Combine(serviceRoot, "src", "LibraryOps.Api", "bin", configuration, "net10.0", "LibraryOps.Api.dll");
        if (!File.Exists(apiDll))
        {
            throw new FileNotFoundException($"API assembly not found at {apiDll}. Build the solution before running integration tests.", apiDll);
        }

        var startInfo = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            WorkingDirectory = Path.GetDirectoryName(apiDll)!,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        startInfo.ArgumentList.Add(apiDll);
        startInfo.Environment["ASPNETCORE_URLS"] = BaseUrl;
        startInfo.Environment["ASPNETCORE_ENVIRONMENT"] = "Production";
        startInfo.Environment["ConnectionStrings__LibraryOps"] = databaseConnectionString;
        startInfo.Environment["LibraryOps__SeedOnStartup"] = "true";
        startInfo.Environment["LibraryOps__ApprovalTtlHours"] = "72";
        startInfo.Environment["Logging__LogLevel__Default"] = "Warning";

        _process = new Process { StartInfo = startInfo, EnableRaisingEvents = true };
        _process.OutputDataReceived += (_, args) =>
        {
            if (args.Data is not null)
            {
                _stdout.Enqueue(args.Data);
            }
        };
        _process.ErrorDataReceived += (_, args) =>
        {
            if (args.Data is not null)
            {
                _stderr.Enqueue(args.Data);
            }
        };
        _process.Start();
        _process.BeginOutputReadLine();
        _process.BeginErrorReadLine();

        using var client = new HttpClient { BaseAddress = new Uri(BaseUrl), Timeout = TimeSpan.FromSeconds(5) };
        var deadline = DateTime.UtcNow.AddSeconds(60);
        while (DateTime.UtcNow < deadline)
        {
            if (_process.HasExited)
            {
                throw new InvalidOperationException(
                    $"Ops API process exited with code {_process.ExitCode}.\nSTDOUT:\n{string.Join('\n', _stdout)}\nSTDERR:\n{string.Join('\n', _stderr)}");
            }

            try
            {
                using var response = await client.GetAsync("/health/ready");
                if (response.IsSuccessStatusCode)
                {
                    return;
                }
            }
            catch (HttpRequestException)
            {
                // Not listening yet.
            }

            await Task.Delay(250);
        }

        throw new TimeoutException(
            $"Ops API did not become ready at {BaseUrl}.\nSTDOUT:\n{string.Join('\n', _stdout)}\nSTDERR:\n{string.Join('\n', _stderr)}");
    }

    private static string FindServiceRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "LibraryOps.sln")))
            {
                return dir.FullName;
            }

            dir = dir.Parent;
        }

        throw new DirectoryNotFoundException("Could not locate apps/ops-service (LibraryOps.sln) from the test output directory.");
    }

    private static int GetFreePort()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        listener.Stop();
        return port;
    }
}

[CollectionDefinition(Name)]
public sealed class IntegrationCollection : ICollectionFixture<IntegrationEnvironment>
{
    public const string Name = "integration";
}

/// <summary>Deterministic controllable clock for expiry and idempotency tests.</summary>
public sealed class ManualTimeProvider : TimeProvider
{
    private DateTimeOffset _now;

    public ManualTimeProvider(DateTimeOffset start) => _now = start;

    public override DateTimeOffset GetUtcNow() => _now;

    public void Advance(TimeSpan by) => _now = _now.Add(by);
}

/// <summary>
/// Manages one isolated SQL Server database per test (created from the shared container)
/// and provides a service provider wired to the real Infrastructure layer.
/// </summary>
public sealed class TestDatabase : IAsyncDisposable
{
    private readonly string _adminConnectionString;

    private TestDatabase(string name, string adminConnectionString, string connectionString)
    {
        Name = name;
        _adminConnectionString = adminConnectionString;
        ConnectionString = connectionString;
    }

    public string Name { get; }

    public string ConnectionString { get; }

    public static async Task<TestDatabase> CreateAsync(string containerConnectionString, bool migrateAndSeed = true)
    {
        var name = "LibraryOps_Test_" + Guid.NewGuid().ToString("N")[..12];
        await using (var admin = new SqlConnection(containerConnectionString))
        {
            await admin.OpenAsync();
            await using var create = admin.CreateCommand();
            create.CommandText = $"CREATE DATABASE [{name}];";
            await create.ExecuteNonQueryAsync();
        }

        var builder = new SqlConnectionStringBuilder(containerConnectionString)
        {
            InitialCatalog = name,
            TrustServerCertificate = true,
            Encrypt = true,
        };
        var database = new TestDatabase(name, containerConnectionString, builder.ConnectionString);

        if (migrateAndSeed)
        {
            await using var provider = database.BuildProvider();
            await using var scope = provider.CreateAsyncScope();
            var context = scope.ServiceProvider.GetRequiredService<LibraryOps.Infrastructure.Persistence.LibraryOpsDbContext>();
            await context.Database.MigrateAsync();
            var seeder = scope.ServiceProvider.GetRequiredService<LibraryOps.Infrastructure.Persistence.DatabaseSeeder>();
            await seeder.SeedAsync();
        }

        return database;
    }

    public ServiceProvider BuildProvider(TimeProvider? timeProvider = null)
    {
        var config = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?>
            {
                ["ConnectionStrings:LibraryOps"] = ConnectionString,
                ["LibraryOps:ApprovalTtlHours"] = "72",
            })
            .Build();

        var services = new ServiceCollection();
        services.AddLogging(logging => logging.SetMinimumLevel(LogLevel.Warning));
        services.AddApplication();
        services.AddInfrastructure(config);
        if (timeProvider is not null)
        {
            services.AddSingleton(timeProvider);
        }

        return services.BuildServiceProvider();
    }

    public async ValueTask DisposeAsync()
    {
        SqlConnection.ClearAllPools();
        try
        {
            await using var admin = new SqlConnection(_adminConnectionString);
            await admin.OpenAsync();
            await using var drop = admin.CreateCommand();
            drop.CommandText = $"IF DB_ID('{Name}') IS NOT NULL BEGIN ALTER DATABASE [{Name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{Name}]; END";
            await drop.ExecuteNonQueryAsync();
        }
        catch (SqlException)
        {
            // Best-effort cleanup; the container is disposed at the end of the run.
        }
    }
}
