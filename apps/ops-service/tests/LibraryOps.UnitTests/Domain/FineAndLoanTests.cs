using LibraryOps.Domain.Entities;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.UnitTests.Domain;

public sealed class FineAndLoanTests
{
    private static Fine NewFine(decimal amount = 20m, decimal? outstanding = null, FineStatus status = FineStatus.Open, string reason = "OVERDUE")
    {
        var outstandingAmount = outstanding ?? amount;
        return new Fine(
            FineId.From("F-9001"),
            LoanId.From("L-9001"),
            MemberId.From("M-9001"),
            Money.Create(amount),
            Money.Create(outstandingAmount),
            new DateOnly(2026, 12, 15),
            status,
            reason);
    }

    [Fact]
    public void Fine_constructor_rejects_invalid_amount_and_status_combinations()
    {
        Assert.Throws<DomainValidationException>(() => NewFine(0m, 0m));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 11m));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 10m, FineStatus.Paid));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 5m, FineStatus.Open));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 10m, FineStatus.PartiallyPaid));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 5m, FineStatus.Waived));
        Assert.Throws<DomainValidationException>(() => NewFine(10m, 10m, FineStatus.Open, " "));
        Assert.Throws<DomainValidationException>(() => new Fine(
            FineId.From("F-9001"), LoanId.From("L-9001"), MemberId.From("M-9001"),
            Money.Create(10m), Money.Create(10m), default, FineStatus.Open, "OVERDUE"));
    }

    [Fact]
    public void Fine_partial_waiver_updates_outstanding_and_status()
    {
        var fine = NewFine(20m);
        fine.ApplyWaiver(Money.Create(8.50m));

        Assert.Equal(11.50m, fine.OutstandingAmount.Amount);
        Assert.Equal(FineStatus.PartiallyPaid, fine.Status);
    }

    [Fact]
    public void Fine_full_waiver_marks_it_waived_and_applies_once()
    {
        var fine = NewFine(20m);
        fine.ApplyWaiver(Money.Create(20m));

        Assert.Equal(0m, fine.OutstandingAmount.Amount);
        Assert.Equal(FineStatus.Waived, fine.Status);
        Assert.Throws<InvalidStateTransitionException>(() => fine.ApplyWaiver(Money.Create(1m)));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-5)]
    public void Fine_rejects_non_positive_waivers(int amount)
    {
        var fine = NewFine(20m);
        Assert.Throws<DomainValidationException>(() => fine.ApplyWaiver(Money.Create(amount)));
    }

    [Fact]
    public void Fine_rejects_waiver_above_outstanding_balance()
    {
        var fine = NewFine(20m, 12m, FineStatus.PartiallyPaid);
        Assert.Throws<DomainValidationException>(() => fine.ApplyWaiver(Money.Create(12.01m)));
        Assert.Equal(12m, fine.OutstandingAmount.Amount);
    }

    [Theory]
    [InlineData(FineStatus.Paid)]
    [InlineData(FineStatus.Waived)]
    [InlineData(FineStatus.Void)]
    public void Fine_cannot_be_waived_from_terminal_status(FineStatus status)
    {
        var fine = NewFine(20m, 0m, status);
        Assert.Throws<InvalidStateTransitionException>(() => fine.ApplyWaiver(Money.Create(1m)));
    }

    [Fact]
    public void Loan_enforces_date_and_return_status_consistency()
    {
        var loan = new Loan(
            LoanId.From("L-9001"), MemberId.From("M-9001"), ItemId.From("I-9001"),
            new DateOnly(2026, 12, 1), new DateOnly(2026, 12, 15), new DateOnly(2026, 12, 16), LoanStatus.Returned);
        Assert.Equal(LoanStatus.Returned, loan.Status);

        Assert.Throws<DomainValidationException>(() => new Loan(
            LoanId.From("L-9001"), MemberId.From("M-9001"), ItemId.From("I-9001"),
            new DateOnly(2026, 12, 15), new DateOnly(2026, 12, 1), null, LoanStatus.Active));
        Assert.Throws<DomainValidationException>(() => new Loan(
            LoanId.From("L-9001"), MemberId.From("M-9001"), ItemId.From("I-9001"),
            new DateOnly(2026, 12, 1), new DateOnly(2026, 12, 15), null, LoanStatus.Returned));
        Assert.Throws<DomainValidationException>(() => new Loan(
            LoanId.From("L-9001"), MemberId.From("M-9001"), ItemId.From("I-9001"),
            new DateOnly(2026, 12, 1), new DateOnly(2026, 12, 15), new DateOnly(2026, 12, 10), LoanStatus.Active));
    }

    [Fact]
    public void LibraryHours_validates_open_and_closed_days()
    {
        var open = LibraryHours.Open(new DateOnly(2026, 12, 14), new TimeOnly(8, 0), new TimeOnly(23, 0));
        Assert.False(open.IsClosed);

        var closed = LibraryHours.Closed(new DateOnly(2026, 12, 15), "Winter storm closure (synthetic)");
        Assert.True(closed.IsClosed);
        Assert.Equal("Winter storm closure (synthetic)", closed.ClosureReason);

        Assert.Throws<DomainValidationException>(() => LibraryHours.Open(new DateOnly(2026, 12, 14), new TimeOnly(23, 0), new TimeOnly(8, 0)));
        Assert.Throws<DomainValidationException>(() => LibraryHours.Closed(new DateOnly(2026, 12, 15), " "));
        Assert.Throws<DomainValidationException>(() => LibraryHours.Open(default, new TimeOnly(8, 0), new TimeOnly(9, 0)));
    }
}
