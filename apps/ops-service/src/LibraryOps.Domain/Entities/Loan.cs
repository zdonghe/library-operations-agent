using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

public enum LoanStatus
{
    Active,
    Returned,
    Overdue,
}

/// <summary>A synthetic library loan record used as evidence for fine review.</summary>
public sealed class Loan
{
    public LoanId Id { get; private set; }
    public MemberId MemberId { get; private set; }
    public ItemId ItemId { get; private set; }
    public DateOnly CheckedOutOn { get; private set; }
    public DateOnly DueOn { get; private set; }
    public DateOnly? ReturnedOn { get; private set; }
    public LoanStatus Status { get; private set; }

    private Loan()
    {
        Id = default;
        MemberId = default;
        ItemId = default;
    }

    public Loan(
        LoanId id,
        MemberId memberId,
        ItemId itemId,
        DateOnly checkedOutOn,
        DateOnly dueOn,
        DateOnly? returnedOn,
        LoanStatus status)
    {
        if (dueOn < checkedOutOn)
        {
            throw new DomainValidationException("Loan due date cannot be before the checkout date.");
        }

        if (returnedOn is not null && returnedOn < checkedOutOn)
        {
            throw new DomainValidationException("Loan return date cannot be before the checkout date.");
        }

        if (status == LoanStatus.Returned && returnedOn is null)
        {
            throw new DomainValidationException("A returned loan requires a return date.");
        }

        if (status is LoanStatus.Active or LoanStatus.Overdue && returnedOn is not null)
        {
            throw new DomainValidationException("An active or overdue loan cannot have a return date.");
        }

        Id = id;
        MemberId = memberId;
        ItemId = itemId;
        CheckedOutOn = checkedOutOn;
        DueOn = dueOn;
        ReturnedOn = returnedOn;
        Status = status;
    }
}
