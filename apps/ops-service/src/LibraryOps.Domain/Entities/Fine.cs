using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

public enum FineStatus
{
    Open,
    PartiallyPaid,
    Paid,
    Waived,
    Void,
}

/// <summary>
/// A fine assessed against a member's loan. The outstanding balance decreases only
/// through <see cref="ApplyWaiver"/>, which the application layer calls after a valid
/// approval is executed.
/// </summary>
public sealed class Fine
{
    public FineId Id { get; private set; }
    public LoanId LoanId { get; private set; }
    public MemberId MemberId { get; private set; }
    public Money Amount { get; private set; }
    public Money OutstandingAmount { get; private set; }
    public DateOnly AssessedOn { get; private set; }
    public FineStatus Status { get; private set; }
    public string ReasonCode { get; private set; }
    public byte[] RowVersion { get; private set; } = [];

    private Fine()
    {
        Id = default;
        LoanId = default;
        MemberId = default;
        Amount = Money.Zero;
        OutstandingAmount = Money.Zero;
        ReasonCode = string.Empty;
    }

    public Fine(
        FineId id,
        LoanId loanId,
        MemberId memberId,
        Money amount,
        Money outstandingAmount,
        DateOnly assessedOn,
        FineStatus status,
        string reasonCode)
    {
        if (amount.Amount <= 0m)
        {
            throw new DomainValidationException("Fine amount must be positive.");
        }

        if (outstandingAmount.Amount > amount.Amount)
        {
            throw new DomainValidationException("Outstanding amount cannot exceed the original fine amount.");
        }

        if (assessedOn == default)
        {
            throw new DomainValidationException("Fine assessment date is required.");
        }

        if (string.IsNullOrWhiteSpace(reasonCode))
        {
            throw new DomainValidationException("Fine reason code is required.");
        }

        if (status == FineStatus.Open && outstandingAmount != amount)
        {
            throw new DomainValidationException("An open fine must have its full amount outstanding.");
        }

        if (status == FineStatus.PartiallyPaid && (outstandingAmount.Amount <= 0m || outstandingAmount.Amount >= amount.Amount))
        {
            throw new DomainValidationException("A partially paid fine must have an outstanding amount between zero and the original amount.");
        }

        if ((status is FineStatus.Paid or FineStatus.Waived or FineStatus.Void) && outstandingAmount.Amount != 0m)
        {
            throw new DomainValidationException($"A {status} fine must have a zero outstanding amount.");
        }

        Id = id;
        LoanId = loanId;
        MemberId = memberId;
        Amount = amount;
        OutstandingAmount = outstandingAmount;
        AssessedOn = assessedOn;
        Status = status;
        ReasonCode = reasonCode.Trim();
    }

    /// <summary>
    /// Applies an approved waiver amount. Partial waivers leave the fine partially paid;
    /// a waiver that clears the balance marks the fine waived.
    /// </summary>
    public void ApplyWaiver(Money amount)
    {
        if (Status is not (FineStatus.Open or FineStatus.PartiallyPaid))
        {
            throw new InvalidStateTransitionException($"Fine {Id} cannot be waived because its status is {Status}.");
        }

        if (amount.Amount <= 0m)
        {
            throw new DomainValidationException("Waiver amount must be positive.");
        }

        if (amount > OutstandingAmount)
        {
            throw new DomainValidationException("Waiver amount cannot exceed the outstanding fine balance.");
        }

        OutstandingAmount = OutstandingAmount - amount;
        Status = OutstandingAmount.Amount == 0m ? FineStatus.Waived : FineStatus.PartiallyPaid;
    }
}
