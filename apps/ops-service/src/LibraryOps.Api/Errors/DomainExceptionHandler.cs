using LibraryOps.Domain.Exceptions;
using Microsoft.AspNetCore.Diagnostics;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;

namespace LibraryOps.Api.Errors;

/// <summary>
/// Maps domain and persistence rule violations to RFC 7807 Problem Details with safe,
/// client-appropriate messages. Unexpected exceptions are logged and answered with a
/// generic 500 response that never includes exception details.
/// </summary>
public sealed class DomainExceptionHandler : IExceptionHandler
{
    private readonly IProblemDetailsService _problemDetails;
    private readonly ILogger<DomainExceptionHandler> _logger;

    public DomainExceptionHandler(IProblemDetailsService problemDetails, ILogger<DomainExceptionHandler> logger)
    {
        _problemDetails = problemDetails;
        _logger = logger;
    }

    public async ValueTask<bool> TryHandleAsync(HttpContext httpContext, Exception exception, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(httpContext);

        if (exception is not DomainException domainException)
        {
            _logger.LogError(exception, "Unhandled exception for {Method} {Path}", httpContext.Request.Method, httpContext.Request.Path);
            return false;
        }

        var (status, code, title) = domainException switch
        {
            DomainValidationException => (StatusCodes.Status400BadRequest, "validation_failed", "Invalid request"),
            NotFoundException => (StatusCodes.Status404NotFound, "not_found", "Resource not found"),
            ApprovalExpiredException => (StatusCodes.Status409Conflict, "approval_expired", "Approval expired"),
            ApprovalRequiredException => (StatusCodes.Status409Conflict, "approval_required", "Approval required"),
            IdempotencyConflictException => (StatusCodes.Status409Conflict, "idempotency_conflict", "Idempotency conflict"),
            InvalidStateTransitionException => (StatusCodes.Status409Conflict, "invalid_state_transition", "Invalid state transition"),
            DuplicateKeyException => (StatusCodes.Status409Conflict, "conflict", "Resource conflict"),
            ConcurrencyConflictException => (StatusCodes.Status409Conflict, "concurrent_update", "Concurrent update conflict"),
            _ => (StatusCodes.Status400BadRequest, "domain_rule_violation", "Request failed a domain rule"),
        };

        httpContext.Response.StatusCode = status;
        var problem = new ProblemDetails
        {
            Status = status,
            Title = title,
            Detail = domainException.Message,
            Type = $"https://library-operations-agent.invalid/problems/{code}",
        };
        problem.Extensions["code"] = code;
        problem.Extensions["traceId"] = httpContext.TraceIdentifier;

        return await _problemDetails.TryWriteAsync(new ProblemDetailsContext
        {
            HttpContext = httpContext,
            ProblemDetails = problem,
            Exception = domainException,
        }).ConfigureAwait(false);
    }
}
