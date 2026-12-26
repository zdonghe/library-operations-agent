namespace LibraryOps.Application.Abstractions;

/// <summary>Runtime options for the operations service, bound from the LibraryOps configuration section.</summary>
public sealed class LibraryOpsOptions
{
    public const string SectionName = "LibraryOps";

    /// <summary>How long a supervisor approval remains valid, in hours.</summary>
    public int ApprovalTtlHours { get; set; } = 72;
}
