# syntax=docker/dockerfile:1.7
# Build context is the repository root because synthetic seed fixtures live in data/seed.
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY apps/ops-service/LibraryOps.sln ./apps/ops-service/
COPY apps/ops-service/src/LibraryOps.Domain/LibraryOps.Domain.csproj ./apps/ops-service/src/LibraryOps.Domain/
COPY apps/ops-service/src/LibraryOps.Application/LibraryOps.Application.csproj ./apps/ops-service/src/LibraryOps.Application/
COPY apps/ops-service/src/LibraryOps.Infrastructure/LibraryOps.Infrastructure.csproj ./apps/ops-service/src/LibraryOps.Infrastructure/
COPY apps/ops-service/src/LibraryOps.Api/LibraryOps.Api.csproj ./apps/ops-service/src/LibraryOps.Api/
RUN dotnet restore apps/ops-service/src/LibraryOps.Api/LibraryOps.Api.csproj

COPY apps/ops-service/ ./apps/ops-service/
COPY data/seed/ ./data/seed/
RUN dotnet publish apps/ops-service/src/LibraryOps.Api/LibraryOps.Api.csproj \
    -c Release -o /app/publish --no-restore /p:UseAppHost=false /p:OpenApiGenerateDocuments=false

FROM mcr.microsoft.com/dotnet/aspnet:11.0 AS final
WORKDIR /app
ENV ASPNETCORE_URLS=http://+:8092 \
    ASPNETCORE_ENVIRONMENT=Production \
    DOTNET_EnableDiagnostics=0
EXPOSE 8092
USER $APP_UID
COPY --from=build /app/publish .
ENTRYPOINT ["dotnet", "LibraryOps.Api.dll"]
