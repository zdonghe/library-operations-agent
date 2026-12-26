using System.Text.RegularExpressions;

namespace LibraryOps.Application.Services;

internal static partial class Correlation
{
    [GeneratedRegex("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$", RegexOptions.CultureInvariant)]
    private static partial Regex Pattern();

    /// <summary>Accepts a safe correlation id from the caller or generates a new one.</summary>
    public static string Normalize(string? value)
    {
        if (!string.IsNullOrWhiteSpace(value))
        {
            var trimmed = value.Trim();
            if (Pattern().IsMatch(trimmed))
            {
                return trimmed;
            }
        }

        return Guid.NewGuid().ToString("N");
    }
}
