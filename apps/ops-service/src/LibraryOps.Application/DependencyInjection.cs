using LibraryOps.Application.Services;
using Microsoft.Extensions.DependencyInjection;

namespace LibraryOps.Application;

public static class DependencyInjection
{
    /// <summary>Registers application use cases. Callers register persistence and TimeProvider.</summary>
    public static IServiceCollection AddApplication(this IServiceCollection services)
    {
        services.AddScoped<FineWaiverService>();
        services.AddScoped<LibraryQueryService>();
        return services;
    }
}
