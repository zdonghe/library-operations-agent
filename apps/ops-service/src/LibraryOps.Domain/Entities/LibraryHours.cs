using LibraryOps.Domain.Exceptions;

namespace LibraryOps.Domain.Entities;

/// <summary>Opening hours or a closure day for one calendar date.</summary>
public sealed class LibraryHours
{
    public DateOnly Date { get; private set; }
    public bool IsClosed { get; private set; }
    public TimeOnly? OpensAt { get; private set; }
    public TimeOnly? ClosesAt { get; private set; }
    public string? ClosureReason { get; private set; }

    private LibraryHours()
    {
    }

    private LibraryHours(DateOnly date, bool isClosed, TimeOnly? opensAt, TimeOnly? closesAt, string? closureReason)
    {
        Date = date;
        IsClosed = isClosed;
        OpensAt = opensAt;
        ClosesAt = closesAt;
        ClosureReason = closureReason;
    }

    public static LibraryHours Open(DateOnly date, TimeOnly opensAt, TimeOnly closesAt)
    {
        if (date == default)
        {
            throw new DomainValidationException("Library hours date is required.");
        }

        if (opensAt >= closesAt)
        {
            throw new DomainValidationException("Library opening time must be before closing time.");
        }

        return new LibraryHours(date, false, opensAt, closesAt, null);
    }

    public static LibraryHours Closed(DateOnly date, string closureReason)
    {
        if (date == default)
        {
            throw new DomainValidationException("Library hours date is required.");
        }

        if (string.IsNullOrWhiteSpace(closureReason))
        {
            throw new DomainValidationException("A closed day requires a closure reason.");
        }

        return new LibraryHours(date, true, null, null, closureReason.Trim());
    }
}
