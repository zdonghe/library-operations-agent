using System.Globalization;
using System.Text.RegularExpressions;
using LibraryOps.Domain.Exceptions;

namespace LibraryOps.Domain.ValueObjects;

/// <summary>Shared validation for strongly typed string identifiers.</summary>
internal static partial class IdValidation
{
    [GeneratedRegex("^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$", RegexOptions.CultureInvariant)]
    private static partial Regex Pattern();

    public static string Require(string? value, string paramName)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            throw new DomainValidationException($"{paramName} is required.");
        }

        var trimmed = value.Trim();
        if (!Pattern().IsMatch(trimmed))
        {
            throw new DomainValidationException(
                $"{paramName} must be 1-32 characters of letters, digits, hyphen, or underscore.");
        }

        return trimmed;
    }
}

/// <summary>Identifier for a fine record, for example F-1042.</summary>
public readonly record struct FineId
{
    public string Value { get; }

    private FineId(string value) => Value = value;

    public static FineId From(string? value) => new(IdValidation.Require(value, nameof(FineId)));

    public override string ToString() => Value;
}

/// <summary>Identifier for a loan record, for example L-2042.</summary>
public readonly record struct LoanId
{
    public string Value { get; }

    private LoanId(string value) => Value = value;

    public static LoanId From(string? value) => new(IdValidation.Require(value, nameof(LoanId)));

    public override string ToString() => Value;
}

/// <summary>Identifier for a library member (synthetic data only).</summary>
public readonly record struct MemberId
{
    public string Value { get; }

    private MemberId(string value) => Value = value;

    public static MemberId From(string? value) => new(IdValidation.Require(value, nameof(MemberId)));

    public override string ToString() => Value;
}

/// <summary>Identifier for a catalog item.</summary>
public readonly record struct ItemId
{
    public string Value { get; }

    private ItemId(string value) => Value = value;

    public static ItemId From(string? value) => new(IdValidation.Require(value, nameof(ItemId)));

    public override string ToString() => Value;
}

/// <summary>Identifier for a waiver request. Generated as W- followed by 10 hex characters.</summary>
public readonly record struct WaiverId
{
    public string Value { get; }

    private WaiverId(string value) => Value = value;

    public static WaiverId From(string? value) => new(IdValidation.Require(value, nameof(WaiverId)));

    public static WaiverId New() => From("W-" + Guid.NewGuid().ToString("N", CultureInfo.InvariantCulture)[..10].ToUpperInvariant());

    public override string ToString() => Value;
}

/// <summary>Identifier for an approval record. Generated as A- followed by 10 hex characters.</summary>
public readonly record struct ApprovalId
{
    public string Value { get; }

    private ApprovalId(string value) => Value = value;

    public static ApprovalId From(string? value) => new(IdValidation.Require(value, nameof(ApprovalId)));

    public static ApprovalId New() => From("A-" + Guid.NewGuid().ToString("N", CultureInfo.InvariantCulture)[..10].ToUpperInvariant());

    public override string ToString() => Value;
}

/// <summary>Identifier for an execution record. Generated as E- followed by 10 hex characters.</summary>
public readonly record struct ExecutionId
{
    public string Value { get; }

    private ExecutionId(string value) => Value = value;

    public static ExecutionId From(string? value) => new(IdValidation.Require(value, nameof(ExecutionId)));

    public static ExecutionId New() => From("E-" + Guid.NewGuid().ToString("N", CultureInfo.InvariantCulture)[..10].ToUpperInvariant());

    public override string ToString() => Value;
}
