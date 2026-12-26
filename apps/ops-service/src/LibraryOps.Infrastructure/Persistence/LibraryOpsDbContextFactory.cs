using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Design;

namespace LibraryOps.Infrastructure.Persistence;

/// <summary>Design-time factory used only by `dotnet ef` tooling. It never connects to a database.</summary>
public sealed class LibraryOpsDbContextFactory : IDesignTimeDbContextFactory<LibraryOpsDbContext>
{
    public LibraryOpsDbContext CreateDbContext(string[] args)
    {
        var connectionString = Environment.GetEnvironmentVariable("LIBRARY_OPS_SQL_CONNECTION")
            ?? "Server=localhost;Database=LibraryOps;Trusted_Connection=True;TrustServerCertificate=True";
        var options = new DbContextOptionsBuilder<LibraryOpsDbContext>()
            .UseSqlServer(connectionString)
            .Options;
        return new LibraryOpsDbContext(options);
    }
}
