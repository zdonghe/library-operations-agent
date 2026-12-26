using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

public enum MembershipStatus
{
    Active,
    Suspended,
    Expired,
}

public enum MemberStanding
{
    Good,
    Restricted,
}

/// <summary>
/// A synthetic library member. Only a synthetic display label is stored; there is no
/// real personal or contact data anywhere in this proof-of-concept.
/// </summary>
public sealed class Member
{
    public MemberId Id { get; private set; }
    public string DisplayName { get; private set; }
    public MembershipStatus MembershipStatus { get; private set; }
    public MemberStanding Standing { get; private set; }

    private Member()
    {
        Id = default;
        DisplayName = string.Empty;
    }

    public Member(MemberId id, string displayName, MembershipStatus membershipStatus, MemberStanding standing)
    {
        if (string.IsNullOrWhiteSpace(displayName))
        {
            throw new DomainValidationException("Member display name is required.");
        }

        Id = id;
        DisplayName = displayName.Trim();
        MembershipStatus = membershipStatus;
        Standing = standing;
    }
}
