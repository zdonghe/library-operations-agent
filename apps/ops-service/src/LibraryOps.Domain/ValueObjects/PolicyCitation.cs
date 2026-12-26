using System.Text.RegularExpressions;
using LibraryOps.Domain.Exceptions;

namespace LibraryOps.Domain.ValueObjects;

/// <summary>
/// A reference to a specific section of a policy document that supports a waiver decision.
/// </summary>
public sealed partial record PolicyCitation
{
    public string DocumentId { get; }
    public string Section { get; }
    public DateOnly EffectiveDate { get; }

    public PolicyCitation(string documentId, string section, DateOnly effectiveDate)
    {
        if (string.IsNullOrWhiteSpace(documentId))
        {
            throw new DomainValidationException("Citation document id is required.");
        }

        DocumentId = documentId.Trim();
        if (!DocumentIdPattern().IsMatch(DocumentId))
        {
            throw new DomainValidationException(
                "Citation document id must be 2-64 characters of uppercase letters, digits, hyphen, or underscore.");
        }

        if (string.IsNullOrWhiteSpace(section))
        {
            throw new DomainValidationException("Citation section is required.");
        }

        Section = section.Trim();
        if (!SectionPattern().IsMatch(Section) || Section.Length > 32)
        {
            throw new DomainValidationException("Citation section must be 1-32 characters of digits, letters, dots, or hyphens.");
        }

        if (effectiveDate == default)
        {
            throw new DomainValidationException("Citation effective date is required.");
        }

        EffectiveDate = effectiveDate;
    }

    [GeneratedRegex("^[A-Z0-9][A-Z0-9_-]{1,63}$", RegexOptions.CultureInvariant)]
    private static partial Regex DocumentIdPattern();

    [GeneratedRegex("^[A-Za-z0-9][A-Za-z0-9.-]*$", RegexOptions.CultureInvariant)]
    private static partial Regex SectionPattern();

    public string Reference => $"{DocumentId}#{Section}";
}
