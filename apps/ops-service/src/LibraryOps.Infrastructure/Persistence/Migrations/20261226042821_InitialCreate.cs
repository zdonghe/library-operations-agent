using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace LibraryOps.Infrastructure.Persistence.Migrations
{
    /// <inheritdoc />
    public partial class InitialCreate : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "AuditEvents",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("SqlServer:Identity", "1, 1"),
                    AggregateType = table.Column<string>(type: "nvarchar(40)", maxLength: 40, nullable: false),
                    AggregateId = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: false),
                    EventType = table.Column<string>(type: "nvarchar(80)", maxLength: 80, nullable: false),
                    Actor = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: false),
                    CorrelationId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: false),
                    OccurredAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: false),
                    PayloadJson = table.Column<string>(type: "nvarchar(4000)", maxLength: 4000, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_AuditEvents", x => x.Id);
                    table.CheckConstraint("CK_AuditEvents_Payload_IsJson", "ISJSON([PayloadJson]) = 1");
                });

            migrationBuilder.CreateTable(
                name: "LibraryHours",
                columns: table => new
                {
                    Date = table.Column<DateOnly>(type: "date", nullable: false),
                    IsClosed = table.Column<bool>(type: "bit", nullable: false),
                    OpensAt = table.Column<TimeOnly>(type: "time(0)", nullable: true),
                    ClosesAt = table.Column<TimeOnly>(type: "time(0)", nullable: true),
                    ClosureReason = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_LibraryHours", x => x.Date);
                    table.CheckConstraint("CK_LibraryHours_Open_Consistent", "([IsClosed] = 1 AND [OpensAt] IS NULL AND [ClosesAt] IS NULL AND [ClosureReason] IS NOT NULL) OR ([IsClosed] = 0 AND [OpensAt] IS NOT NULL AND [ClosesAt] IS NOT NULL AND [OpensAt] < [ClosesAt] AND [ClosureReason] IS NULL)");
                });

            migrationBuilder.CreateTable(
                name: "Members",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    DisplayName = table.Column<string>(type: "nvarchar(120)", maxLength: 120, nullable: false),
                    MembershipStatus = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false),
                    Standing = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Members", x => x.Id);
                    table.CheckConstraint("CK_Members_MembershipStatus_Valid", "[MembershipStatus] IN ('Active','Suspended','Expired')");
                    table.CheckConstraint("CK_Members_Standing_Valid", "[Standing] IN ('Good','Restricted')");
                });

            migrationBuilder.CreateTable(
                name: "Loans",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    MemberId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    ItemId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    CheckedOutOn = table.Column<DateOnly>(type: "date", nullable: false),
                    DueOn = table.Column<DateOnly>(type: "date", nullable: false),
                    ReturnedOn = table.Column<DateOnly>(type: "date", nullable: true),
                    Status = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Loans", x => x.Id);
                    table.CheckConstraint("CK_Loans_Due_After_Checkout", "[DueOn] >= [CheckedOutOn]");
                    table.CheckConstraint("CK_Loans_Returned_After_Checkout", "[ReturnedOn] IS NULL OR [ReturnedOn] >= [CheckedOutOn]");
                    table.CheckConstraint("CK_Loans_Status_Returned_Consistent", "([Status] = 'Returned' AND [ReturnedOn] IS NOT NULL) OR ([Status] IN ('Active','Overdue') AND [ReturnedOn] IS NULL)");
                    table.CheckConstraint("CK_Loans_Status_Valid", "[Status] IN ('Active','Returned','Overdue')");
                    table.ForeignKey(
                        name: "FK_Loans_Members_MemberId",
                        column: x => x.MemberId,
                        principalTable: "Members",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "Fines",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    LoanId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    MemberId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    Amount = table.Column<decimal>(type: "decimal(12,2)", nullable: false),
                    OutstandingAmount = table.Column<decimal>(type: "decimal(12,2)", nullable: false),
                    AssessedOn = table.Column<DateOnly>(type: "date", nullable: false),
                    Status = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false),
                    ReasonCode = table.Column<string>(type: "nvarchar(40)", maxLength: 40, nullable: false),
                    RowVersion = table.Column<byte[]>(type: "rowversion", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Fines", x => x.Id);
                    table.CheckConstraint("CK_Fines_Amount_Positive", "[Amount] > 0");
                    table.CheckConstraint("CK_Fines_Outstanding_Within_Amount", "[OutstandingAmount] >= 0 AND [OutstandingAmount] <= [Amount]");
                    table.CheckConstraint("CK_Fines_Status_Balance_Consistent", "([Status] IN ('Paid','Waived','Void') AND [OutstandingAmount] = 0) OR ([Status] = 'Open' AND [OutstandingAmount] = [Amount]) OR ([Status] = 'PartiallyPaid' AND [OutstandingAmount] > 0 AND [OutstandingAmount] < [Amount])");
                    table.CheckConstraint("CK_Fines_Status_Valid", "[Status] IN ('Open','PartiallyPaid','Paid','Waived','Void')");
                    table.ForeignKey(
                        name: "FK_Fines_Loans_LoanId",
                        column: x => x.LoanId,
                        principalTable: "Loans",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_Fines_Members_MemberId",
                        column: x => x.MemberId,
                        principalTable: "Members",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "Waivers",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    FineId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    LoanId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    MemberId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    RequestedAmount = table.Column<decimal>(type: "decimal(12,2)", nullable: false),
                    ReasonCode = table.Column<string>(type: "nvarchar(40)", maxLength: 40, nullable: false),
                    Reason = table.Column<string>(type: "nvarchar(1000)", maxLength: 1000, nullable: false),
                    EvidenceJson = table.Column<string>(type: "nvarchar(max)", maxLength: 20000, nullable: false),
                    Status = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false),
                    ApprovalId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    CreatedBy = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: false),
                    CreatedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: false),
                    DecidedBy = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    DecidedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: true),
                    DecisionNote = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    ExecutedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: true),
                    ExecutedBy = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    ExecutionIdempotencyKey = table.Column<string>(type: "nvarchar(128)", maxLength: 128, nullable: true),
                    RowVersion = table.Column<byte[]>(type: "rowversion", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Waivers", x => x.Id);
                    table.CheckConstraint("CK_Waivers_Amount_Positive", "[RequestedAmount] > 0");
                    table.CheckConstraint("CK_Waivers_Decision_Consistent", "([Status] = 'PendingApproval' AND [DecidedAt] IS NULL) OR ([Status] = 'Executed' AND [ExecutedAt] IS NOT NULL) OR ([Status] IN ('Approved','Rejected','Expired') AND [DecidedAt] IS NOT NULL)");
                    table.CheckConstraint("CK_Waivers_Status_Valid", "[Status] IN ('PendingApproval','Approved','Rejected','Executed','Expired')");
                    table.ForeignKey(
                        name: "FK_Waivers_Fines_FineId",
                        column: x => x.FineId,
                        principalTable: "Fines",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_Waivers_Loans_LoanId",
                        column: x => x.LoanId,
                        principalTable: "Loans",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_Waivers_Members_MemberId",
                        column: x => x.MemberId,
                        principalTable: "Members",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "Approvals",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    WaiverId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    Status = table.Column<string>(type: "nvarchar(24)", maxLength: 24, nullable: false),
                    CreatedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: false),
                    ExpiresAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: false),
                    DecidedBy = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    DecidedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: true),
                    Comment = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    RowVersion = table.Column<byte[]>(type: "rowversion", rowVersion: true, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Approvals", x => x.Id);
                    table.CheckConstraint("CK_Approvals_Decision_Consistent", "([Status] = 'Pending' AND [DecidedAt] IS NULL) OR ([Status] = 'Expired') OR ([Status] IN ('Approved','Rejected') AND [DecidedAt] IS NOT NULL AND [DecidedBy] IS NOT NULL)");
                    table.CheckConstraint("CK_Approvals_Expiry_After_Creation", "[ExpiresAt] > [CreatedAt]");
                    table.CheckConstraint("CK_Approvals_Status_Valid", "[Status] IN ('Pending','Approved','Rejected','Expired')");
                    table.ForeignKey(
                        name: "FK_Approvals_Waivers_WaiverId",
                        column: x => x.WaiverId,
                        principalTable: "Waivers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "WaiverCitations",
                columns: table => new
                {
                    WaiverId = table.Column<string>(type: "nvarchar(32)", nullable: false),
                    Ordinal = table.Column<int>(type: "int", nullable: false)
                        .Annotation("SqlServer:Identity", "1, 1"),
                    DocumentId = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: false),
                    Section = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    EffectiveDate = table.Column<DateOnly>(type: "date", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_WaiverCitations", x => new { x.WaiverId, x.Ordinal });
                    table.ForeignKey(
                        name: "FK_WaiverCitations_Waivers_WaiverId",
                        column: x => x.WaiverId,
                        principalTable: "Waivers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "WaiverExecutions",
                columns: table => new
                {
                    Id = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    WaiverId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    ApprovalId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    FineId = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: false),
                    IdempotencyKey = table.Column<string>(type: "nvarchar(128)", maxLength: 128, nullable: false),
                    Amount = table.Column<decimal>(type: "decimal(12,2)", nullable: false),
                    ExecutedBy = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: false),
                    ExecutedAt = table.Column<DateTimeOffset>(type: "datetimeoffset", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_WaiverExecutions", x => x.Id);
                    table.CheckConstraint("CK_WaiverExecutions_Amount_Positive", "[Amount] > 0");
                    table.ForeignKey(
                        name: "FK_WaiverExecutions_Approvals_ApprovalId",
                        column: x => x.ApprovalId,
                        principalTable: "Approvals",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_WaiverExecutions_Fines_FineId",
                        column: x => x.FineId,
                        principalTable: "Fines",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                    table.ForeignKey(
                        name: "FK_WaiverExecutions_Waivers_WaiverId",
                        column: x => x.WaiverId,
                        principalTable: "Waivers",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateIndex(
                name: "IX_Approvals_Status",
                table: "Approvals",
                column: "Status");

            migrationBuilder.CreateIndex(
                name: "UX_Approvals_WaiverId",
                table: "Approvals",
                column: "WaiverId",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_AuditEvents_Aggregate",
                table: "AuditEvents",
                columns: new[] { "AggregateType", "AggregateId", "Id" });

            migrationBuilder.CreateIndex(
                name: "IX_Fines_LoanId",
                table: "Fines",
                column: "LoanId");

            migrationBuilder.CreateIndex(
                name: "IX_Fines_MemberId",
                table: "Fines",
                column: "MemberId");

            migrationBuilder.CreateIndex(
                name: "IX_Loans_MemberId",
                table: "Loans",
                column: "MemberId");

            migrationBuilder.CreateIndex(
                name: "IX_WaiverExecutions_ApprovalId",
                table: "WaiverExecutions",
                column: "ApprovalId");

            migrationBuilder.CreateIndex(
                name: "IX_WaiverExecutions_FineId",
                table: "WaiverExecutions",
                column: "FineId");

            migrationBuilder.CreateIndex(
                name: "UX_Executions_IdempotencyKey",
                table: "WaiverExecutions",
                column: "IdempotencyKey",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "UX_Executions_WaiverId",
                table: "WaiverExecutions",
                column: "WaiverId",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_Waivers_ApprovalId",
                table: "Waivers",
                column: "ApprovalId");

            migrationBuilder.CreateIndex(
                name: "IX_Waivers_LoanId",
                table: "Waivers",
                column: "LoanId");

            migrationBuilder.CreateIndex(
                name: "IX_Waivers_MemberId",
                table: "Waivers",
                column: "MemberId");

            migrationBuilder.CreateIndex(
                name: "UX_Waivers_ActiveFine",
                table: "Waivers",
                column: "FineId",
                unique: true,
                filter: "[Status] IN ('PendingApproval', 'Approved')");

            // Audit events are append-only at the database level as well as in the domain model.
            migrationBuilder.Sql(
                "EXEC(N'CREATE TRIGGER [dbo].[TR_AuditEvents_AppendOnly] ON [dbo].[AuditEvents] AFTER UPDATE, DELETE AS BEGIN SET NOCOUNT ON; THROW 51000, ''AuditEvents is append-only: UPDATE and DELETE are not permitted.'', 1; END;');");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "AuditEvents");

            migrationBuilder.DropTable(
                name: "LibraryHours");

            migrationBuilder.DropTable(
                name: "WaiverCitations");

            migrationBuilder.DropTable(
                name: "WaiverExecutions");

            migrationBuilder.DropTable(
                name: "Approvals");

            migrationBuilder.DropTable(
                name: "Waivers");

            migrationBuilder.DropTable(
                name: "Fines");

            migrationBuilder.DropTable(
                name: "Loans");

            migrationBuilder.DropTable(
                name: "Members");
        }
    }
}
