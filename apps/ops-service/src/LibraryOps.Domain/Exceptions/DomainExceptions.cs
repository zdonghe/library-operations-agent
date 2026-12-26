namespace LibraryOps.Domain.Exceptions;

/// <summary>Base type for rule violations that are safe to surface as client errors.</summary>
public abstract class DomainException : Exception
{
    protected DomainException(string message) : base(message)
    {
    }

    protected DomainException(string message, Exception? innerException) : base(message, innerException)
    {
    }
}

/// <summary>An input or invariant value was outside the allowed domain rules (HTTP 400).</summary>
public sealed class DomainValidationException : DomainException
{
    public DomainValidationException(string message) : base(message)
    {
    }
}

/// <summary>The requested aggregate was not found (HTTP 404).</summary>
public sealed class NotFoundException : DomainException
{
    public NotFoundException(string message) : base(message)
    {
    }
}

/// <summary>A state transition is not permitted from the current state (HTTP 409).</summary>
public sealed class InvalidStateTransitionException : DomainException
{
    public InvalidStateTransitionException(string message) : base(message)
    {
    }
}

/// <summary>Waiver execution was attempted without a valid approval record (HTTP 409).</summary>
public class ApprovalRequiredException : DomainException
{
    public ApprovalRequiredException(string message) : base(message)
    {
    }
}

/// <summary>The approval record has expired and can no longer authorise execution (HTTP 409).</summary>
public sealed class ApprovalExpiredException : ApprovalRequiredException
{
    public ApprovalExpiredException(string message) : base(message)
    {
    }
}

/// <summary>The same idempotency key was already used for a different waiver or approval (HTTP 409).</summary>
public sealed class IdempotencyConflictException : DomainException
{
    public IdempotencyConflictException(string message) : base(message)
    {
    }
}

/// <summary>A database uniqueness constraint rejected a write (HTTP 409).</summary>
public sealed class DuplicateKeyException : DomainException
{
    public string? ConstraintName { get; }

    public DuplicateKeyException(string message, string? constraintName = null, Exception? innerException = null)
        : base(message, innerException)
    {
        ConstraintName = constraintName;
    }
}

/// <summary>An optimistic concurrency token changed between read and write (HTTP 409).</summary>
public sealed class ConcurrencyConflictException : DomainException
{
    public ConcurrencyConflictException(string message, Exception? innerException = null)
        : base(message, innerException)
    {
    }
}
