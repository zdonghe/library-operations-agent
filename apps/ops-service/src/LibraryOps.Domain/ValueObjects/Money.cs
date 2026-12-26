using System.Globalization;
using LibraryOps.Domain.Exceptions;

namespace LibraryOps.Domain.ValueObjects;

/// <summary>
/// A non-negative Canadian-dollar amount with at most two decimal places.
/// All fine and waiver amounts in this proof-of-concept are CAD.
/// </summary>
public readonly record struct Money : IComparable<Money>
{
    public const string CurrencyCode = "CAD";
    private const decimal MaximumAmount = 1_000_000m;

    public decimal Amount { get; }

    private Money(decimal amount) => Amount = amount;

    public static Money Zero => Create(0m);

    public static Money Create(decimal amount)
    {
        if (amount < 0m)
        {
            throw new DomainValidationException("Money amount cannot be negative.");
        }

        if (amount > MaximumAmount)
        {
            throw new DomainValidationException($"Money amount cannot exceed {MaximumAmount.ToString(CultureInfo.InvariantCulture)}.");
        }

        if (decimal.Round(amount, 2) != amount)
        {
            throw new DomainValidationException("Money amount cannot have more than two decimal places.");
        }

        return new Money(amount);
    }

    public static Money operator -(Money left, Money right)
    {
        if (right.Amount > left.Amount)
        {
            throw new DomainValidationException("Subtraction would produce a negative money amount.");
        }

        return Create(left.Amount - right.Amount);
    }

    public int CompareTo(Money other) => Amount.CompareTo(other.Amount);

    public static bool operator <(Money left, Money right) => left.Amount < right.Amount;

    public static bool operator >(Money left, Money right) => left.Amount > right.Amount;

    public static bool operator <=(Money left, Money right) => left.Amount <= right.Amount;

    public static bool operator >=(Money left, Money right) => left.Amount >= right.Amount;

    public override string ToString() => string.Create(CultureInfo.InvariantCulture, $"{Amount:0.00} {CurrencyCode}");
}
