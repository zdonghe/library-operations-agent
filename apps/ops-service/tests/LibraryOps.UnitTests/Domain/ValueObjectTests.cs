using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.UnitTests.Domain;

public sealed class ValueObjectTests
{
    [Fact]
    public void Money_rejects_negative_and_over_precise_amounts()
    {
        Assert.Throws<DomainValidationException>(() => Money.Create(-0.01m));
        Assert.Throws<DomainValidationException>(() => Money.Create(1.234m));
        Assert.Throws<DomainValidationException>(() => Money.Create(1_000_000.01m));
        Assert.Equal(0m, Money.Zero.Amount);
        Assert.Equal("12.50 CAD", Money.Create(12.50m).ToString());
    }

    [Fact]
    public void Money_subtraction_rejects_negative_result()
    {
        var ten = Money.Create(10m);
        var five = Money.Create(5m);
        Assert.Equal(5m, (ten - five).Amount);
        Assert.Throws<DomainValidationException>(() => five - ten);
    }

    [Fact]
    public void Ids_validate_format_and_generated_ids_have_expected_shape()
    {
        Assert.Throws<DomainValidationException>(() => FineId.From(""));
        Assert.Throws<DomainValidationException>(() => FineId.From("bad id with spaces"));
        Assert.Throws<DomainValidationException>(() => FineId.From("F" + new string('1', 32)));

        Assert.Equal("F-1042", FineId.From(" F-1042 ").Value);

        var waiver = WaiverId.New();
        var approval = ApprovalId.New();
        var execution = ExecutionId.New();
        Assert.StartsWith("W-", waiver.Value, StringComparison.Ordinal);
        Assert.StartsWith("A-", approval.Value, StringComparison.Ordinal);
        Assert.StartsWith("E-", execution.Value, StringComparison.Ordinal);
        Assert.Equal(12, waiver.Value.Length);
        Assert.Equal(12, approval.Value.Length);
        Assert.Equal(12, execution.Value.Length);
        Assert.NotEqual(WaiverId.New(), WaiverId.New());
    }

    [Fact]
    public void PolicyCitation_validates_fields_and_builds_reference()
    {
        var citation = new PolicyCitation("FIN-WAIVER-2026", "4.2", new DateOnly(2026, 1, 15));
        Assert.Equal("FIN-WAIVER-2026#4.2", citation.Reference);

        Assert.Throws<DomainValidationException>(() => new PolicyCitation("", "4.2", new DateOnly(2026, 1, 15)));
        Assert.Throws<DomainValidationException>(() => new PolicyCitation("lowercase", "4.2", new DateOnly(2026, 1, 15)));
        Assert.Throws<DomainValidationException>(() => new PolicyCitation("FIN-WAIVER-2026", "", new DateOnly(2026, 1, 15)));
        Assert.Throws<DomainValidationException>(() => new PolicyCitation("FIN-WAIVER-2026", "4.2", default));
    }
}
