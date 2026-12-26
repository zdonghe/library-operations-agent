using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;
using LibraryOps.Domain.Entities;
using LibraryOps.Domain.ValueObjects;
using Microsoft.EntityFrameworkCore;

namespace LibraryOps.Infrastructure.Persistence;

public sealed record SeedSummary(int Members, int Loans, int Fines, int LibraryHours, bool AlreadySeeded);

/// <summary>
/// Loads the committed synthetic seed fixtures embedded in this assembly into an empty
/// database. Idempotent: if any members exist, nothing is written.
/// </summary>
public sealed class DatabaseSeeder(LibraryOpsDbContext db)
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web)
    {
        Converters = { new JsonStringEnumConverter() },
    };

    public async Task<SeedSummary> SeedAsync(CancellationToken cancellationToken = default)
    {
        if (await db.Members.AnyAsync(cancellationToken))
        {
            return new SeedSummary(0, 0, 0, 0, AlreadySeeded: true);
        }

        var members = Read<List<SeedMember>>("members.json")
            .Select(m => new Member(
                MemberId.From(m.Id),
                m.DisplayName,
                Enum.Parse<MembershipStatus>(m.MembershipStatus, ignoreCase: true),
                Enum.Parse<MemberStanding>(m.Standing, ignoreCase: true)))
            .ToArray();
        var loans = Read<List<SeedLoan>>("loans.json")
            .Select(l => new Loan(
                LoanId.From(l.Id),
                MemberId.From(l.MemberId),
                ItemId.From(l.ItemId),
                DateOnly.Parse(l.CheckedOutOn, System.Globalization.CultureInfo.InvariantCulture),
                DateOnly.Parse(l.DueOn, System.Globalization.CultureInfo.InvariantCulture),
                string.IsNullOrWhiteSpace(l.ReturnedOn)
                    ? null
                    : DateOnly.Parse(l.ReturnedOn, System.Globalization.CultureInfo.InvariantCulture),
                Enum.Parse<LoanStatus>(l.Status, ignoreCase: true)))
            .ToArray();
        var fines = Read<List<SeedFine>>("fines.json")
            .Select(f => new Fine(
                FineId.From(f.Id),
                LoanId.From(f.LoanId),
                MemberId.From(f.MemberId),
                Money.Create(f.Amount),
                Money.Create(f.OutstandingAmount),
                DateOnly.Parse(f.AssessedOn, System.Globalization.CultureInfo.InvariantCulture),
                Enum.Parse<FineStatus>(f.Status, ignoreCase: true),
                f.ReasonCode))
            .ToArray();
        var hours = Read<List<SeedHours>>("library-hours.json")
            .Select(h =>
            {
                var date = DateOnly.Parse(h.Date, System.Globalization.CultureInfo.InvariantCulture);
                if (h.IsClosed)
                {
                    return LibraryHours.Closed(date, h.ClosureReason ?? throw new InvalidOperationException($"Closed day {h.Date} needs a closure reason."));
                }

                return LibraryHours.Open(
                    date,
                    TimeOnly.Parse(h.OpensAt ?? throw new InvalidOperationException($"Open day {h.Date} needs OpensAt."), System.Globalization.CultureInfo.InvariantCulture),
                    TimeOnly.Parse(h.ClosesAt ?? throw new InvalidOperationException($"Open day {h.Date} needs ClosesAt."), System.Globalization.CultureInfo.InvariantCulture));
            })
            .ToArray();

        await using var transaction = await db.Database.BeginTransactionAsync(cancellationToken);
        db.Members.AddRange(members);
        await db.SaveChangesAsync(cancellationToken);
        db.Loans.AddRange(loans);
        await db.SaveChangesAsync(cancellationToken);
        db.Fines.AddRange(fines);
        await db.SaveChangesAsync(cancellationToken);
        db.LibraryHours.AddRange(hours);
        await db.SaveChangesAsync(cancellationToken);
        await transaction.CommitAsync(cancellationToken);

        return new SeedSummary(members.Length, loans.Length, fines.Length, hours.Length, AlreadySeeded: false);
    }

    private static T Read<T>(string fileName)
    {
        var assembly = Assembly.GetExecutingAssembly();
        var resourceName = $"LibraryOps.Infrastructure.Seed.{fileName}";
        using var stream = assembly.GetManifestResourceStream(resourceName)
            ?? throw new InvalidOperationException($"Embedded seed resource '{resourceName}' was not found.");
        return JsonSerializer.Deserialize<T>(stream, JsonOptions)
            ?? throw new InvalidOperationException($"Embedded seed resource '{resourceName}' was empty.");
    }

    private sealed record SeedMember(string Id, string DisplayName, string MembershipStatus, string Standing);

    private sealed record SeedLoan(string Id, string MemberId, string ItemId, string CheckedOutOn, string DueOn, string? ReturnedOn, string Status);

    private sealed record SeedFine(string Id, string LoanId, string MemberId, decimal Amount, decimal OutstandingAmount, string AssessedOn, string Status, string ReasonCode);

    private sealed record SeedHours(string Date, bool IsClosed, string? OpensAt, string? ClosesAt, string? ClosureReason);
}
