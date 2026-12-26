using LibraryOps.Application.Contracts;
using LibraryOps.Application.Services;
using LibraryOps.Infrastructure.Persistence;
using LibraryOps.IntegrationTests.Support;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;

namespace LibraryOps.IntegrationTests;

[Collection(IntegrationCollection.Name)]
public sealed class PersistenceConstraintTests
{
    private static readonly DateTimeOffset T0 = new(2026, 12, 26, 12, 0, 0, TimeSpan.Zero);
    private readonly IntegrationEnvironment _env;

    public PersistenceConstraintTests(IntegrationEnvironment environment) => _env = environment;

    [Fact]
    public async Task Audit_events_are_append_only_at_db_and_ef_layers()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));

        await using (var scope = provider.CreateAsyncScope())
        {
            await scope.ServiceProvider.GetRequiredService<FineWaiverService>().CreateWaiverDraftAsync(
                new CreateWaiverDraftCommand(
                    "F-1042", 12m, "LIBRARY_CLOSED", "Library closed.", [new CitationInput("FIN-WAIVER-2026", "4.2", new DateOnly(2026, 1, 15))],
                    "{\"fineId\":\"F-1042\"}", "staff-1", "corr-audit"),
                CancellationToken.None);
        }

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            var connection = db.Database.GetDbConnection();
            await connection.OpenAsync();
            await using var update = connection.CreateCommand();
            update.CommandText = "UPDATE dbo.AuditEvents SET Actor = 'tampered'";
            var updateEx = await Assert.ThrowsAsync<SqlException>(() => update.ExecuteNonQueryAsync());
            Assert.Equal(51000, updateEx.Number);
            Assert.Contains("append-only", updateEx.Message, StringComparison.OrdinalIgnoreCase);

            await using var delete = connection.CreateCommand();
            delete.CommandText = "DELETE FROM dbo.AuditEvents";
            var deleteEx = await Assert.ThrowsAsync<SqlException>(() => delete.ExecuteNonQueryAsync());
            Assert.Equal(51000, deleteEx.Number);

            var auditEvent = await db.AuditEvents.FirstAsync();
            var entry = db.Entry(auditEvent);
            entry.State = EntityState.Modified;
            var efEx = await Assert.ThrowsAsync<InvalidOperationException>(() => db.SaveChangesAsync());
            Assert.Contains("append-only", efEx.Message, StringComparison.OrdinalIgnoreCase);
            entry.State = EntityState.Unchanged;

            db.AuditEvents.Remove(auditEvent);
            var efDeleteEx = await Assert.ThrowsAsync<InvalidOperationException>(() => db.SaveChangesAsync());
            Assert.Contains("append-only", efDeleteEx.Message, StringComparison.OrdinalIgnoreCase);
        }

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            Assert.Equal(2, await db.AuditEvents.CountAsync());
        }
    }

    [Fact]
    public async Task Database_rejects_duplicate_active_waiver_and_invalid_rows()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));

        await using (var scope = provider.CreateAsyncScope())
        {
            await scope.ServiceProvider.GetRequiredService<FineWaiverService>().CreateWaiverDraftAsync(
                new CreateWaiverDraftCommand(
                    "F-1042", 12m, "LIBRARY_CLOSED", "Library closed.", [new CitationInput("FIN-WAIVER-2026", "4.2", new DateOnly(2026, 1, 15))],
                    "{\"fineId\":\"F-1042\"}", "staff-1", "corr-db"),
                CancellationToken.None);
        }

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            var connection = db.Database.GetDbConnection();
            await connection.OpenAsync();

            // Bypass the application service and force a second active waiver for the same fine.
            await using var dupWaiver = connection.CreateCommand();
            dupWaiver.CommandText = """
                INSERT INTO dbo.Waivers (Id, FineId, LoanId, MemberId, RequestedAmount, ReasonCode, Reason, EvidenceJson, Status, ApprovalId, CreatedBy, CreatedAt)
                SELECT 'W-DUPLICATE1', FineId, LoanId, MemberId, RequestedAmount, ReasonCode, Reason, EvidenceJson, 'PendingApproval', 'A-DUPLICATE1', CreatedBy, CreatedAt
                FROM dbo.Waivers
                """;
            var dupEx = await Assert.ThrowsAsync<SqlException>(() => dupWaiver.ExecuteNonQueryAsync());
            Assert.Equal(2601, dupEx.Number);
            Assert.Contains("UX_Waivers_ActiveFine", dupEx.Message, StringComparison.Ordinal);

            await using var negativeFine = connection.CreateCommand();
            negativeFine.CommandText = "UPDATE dbo.Fines SET OutstandingAmount = -1 WHERE Id = 'F-1042'";
            var negativeEx = await Assert.ThrowsAsync<SqlException>(() => negativeFine.ExecuteNonQueryAsync());
            Assert.Equal(547, negativeEx.Number);

            await using var badStatus = connection.CreateCommand();
            badStatus.CommandText = "UPDATE dbo.Waivers SET Status = 'NotAStatus'";
            var badStatusEx = await Assert.ThrowsAsync<SqlException>(() => badStatus.ExecuteNonQueryAsync());
            Assert.Equal(547, badStatusEx.Number);

            await using var badAuditJson = connection.CreateCommand();
            badAuditJson.CommandText = """
                INSERT INTO dbo.AuditEvents (AggregateType, AggregateId, EventType, Actor, CorrelationId, OccurredAt, PayloadJson)
                VALUES ('waiver', 'W-1', 'waiver.created', 'tester', 'corr', SYSDATETIMEOFFSET(), 'not json')
                """;
            var badJsonEx = await Assert.ThrowsAsync<SqlException>(() => badAuditJson.ExecuteNonQueryAsync());
            Assert.Equal(547, badJsonEx.Number);
        }

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            Assert.Equal(1, await db.Waivers.CountAsync());
            var fine = await db.Fines.SingleAsync(f => f.Id == Domain.ValueObjects.FineId.From("F-1042"));
            Assert.Equal(12.00m, fine.OutstandingAmount.Amount);
        }
    }
}
