using LibraryOps.Application.Abstractions;
using LibraryOps.Infrastructure.Persistence;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;

namespace LibraryOps.Infrastructure;

public static class DependencyInjection
{
    public static IServiceCollection AddInfrastructure(this IServiceCollection services, IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(services);
        ArgumentNullException.ThrowIfNull(configuration);

        services.Configure<LibraryOpsOptions>(configuration.GetSection(LibraryOpsOptions.SectionName));
        services.TryAddSingleton(TimeProvider.System);

        var connectionString = ResolveConnectionString(configuration);
        services.AddDbContext<LibraryOpsDbContext>(options =>
        {
            options.UseSqlServer(connectionString, sql =>
            {
                sql.MigrationsAssembly(typeof(LibraryOpsDbContext).Assembly.FullName);
                sql.CommandTimeout(30);
            });
        });

        services.AddScoped<IFineRepository, FineRepository>();
        services.AddScoped<ILoanRepository, LoanRepository>();
        services.AddScoped<IMemberRepository, MemberRepository>();
        services.AddScoped<ILibraryHoursRepository, LibraryHoursRepository>();
        services.AddScoped<IWaiverRepository, WaiverRepository>();
        services.AddScoped<IApprovalRepository, ApprovalRepository>();
        services.AddScoped<IWaiverExecutionRepository, WaiverExecutionRepository>();
        services.AddScoped<IAuditEventRepository, AuditEventRepository>();
        services.AddScoped<IUnitOfWork, UnitOfWork>();
        services.AddScoped<DatabaseSeeder>();
        return services;
    }

    /// <summary>
    /// Resolves the SQL Server connection without embedding secrets in code:
    /// 1) an explicit connection string (local SQL Server container from the environment), or
    /// 2) Azure SQL with Microsoft Entra authentication. By default this is managed identity;
    ///    developers may choose Active Directory Default for their own `az login` session.
    /// </summary>
    public static string ResolveConnectionString(IConfiguration configuration)
    {
        ArgumentNullException.ThrowIfNull(configuration);

        var explicitConnection = configuration.GetConnectionString("LibraryOps")
            ?? configuration["LIBRARY_OPS_SQL_CONNECTION"];
        if (!string.IsNullOrWhiteSpace(explicitConnection))
        {
            return explicitConnection;
        }

        var server = configuration["AZURE_SQL_SERVER"];
        if (!string.IsNullOrWhiteSpace(server))
        {
            var database = configuration["AZURE_SQL_DATABASE"] ?? "LibraryOps";
            var authMode = configuration["AZURE_SQL_AUTH"] ?? "ManagedIdentity";
            string authentication;
            if (authMode.Equals("ActiveDirectoryDefault", StringComparison.OrdinalIgnoreCase) ||
                authMode.Equals("Default", StringComparison.OrdinalIgnoreCase))
            {
                authentication = "Authentication=Active Directory Default";
            }
            else
            {
                authentication = "Authentication=Active Directory Managed Identity";
                var clientId = configuration["AZURE_SQL_MANAGED_IDENTITY_CLIENT_ID"];
                if (!string.IsNullOrWhiteSpace(clientId))
                {
                    authentication += $";User Id={clientId.Trim()}";
                }
            }

            return $"Server=tcp:{server.Trim()},1433;Database={database.Trim()};{authentication};Encrypt=True;TrustServerCertificate=False;";
        }

        // No configuration: fall back to a local SQL Server default so tooling (for example
        // OpenAPI document generation or liveness checks) can start without a database.
        // Readiness fails until a reachable SQL Server is configured.
        return "Server=localhost,1433;Database=LibraryOps;Integrated Security=True;TrustServerCertificate=True;Encrypt=True";
    }
}
