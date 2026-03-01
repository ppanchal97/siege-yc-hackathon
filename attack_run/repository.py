import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

from .attack_run import AttackRun, AttackRunStatus

logger = logging.getLogger(__name__)


class AttackRunRepository:
    """Repository for attack run CRUD operations in MongoDB."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        """Initialize repository with database connection.

        Args:
            db: Motor database instance.
        """
        self._collection = db["attack_runs"]

    async def create(self, attack_run: AttackRun) -> None:
        """Insert a new attack run.

        Args:
            attack_run: The attack run to insert.
        """
        doc = attack_run.to_dict()
        await self._collection.insert_one(doc)
        logger.info(
            "Created attack run %s for org %s",
            attack_run.id,
            attack_run.organization_id,
        )

    async def get(
        self, attack_run_id: str, organization_id: str | None = None
    ) -> AttackRun | None:
        """Get an attack run by ID, optionally scoped to organization.

        Args:
            attack_run_id: The attack run ID to look up.
            organization_id: Optional Clerk organization ID for tenant isolation.
                If None, returns attack run regardless of organization (for internal use).

        Returns:
            AttackRun if found, None otherwise.
        """
        query: dict = {"_id": attack_run_id}
        if organization_id:
            query["organization_id"] = organization_id

        doc = await self._collection.find_one(query)
        if doc is None:
            return None

        return AttackRun.from_dict(doc)

    async def update(self, attack_run: AttackRun) -> None:
        """Update an existing attack run.

        Args:
            attack_run: The attack run with updated fields.
        """
        doc = attack_run.to_dict()
        await self._collection.replace_one({"_id": attack_run.id}, doc)
        logger.info(
            "Updated attack run %s (status=%s, stage=%s)",
            attack_run.id,
            attack_run.status.value,
            attack_run.stage.value,
        )

    async def find_by_status(
        self, statuses: list[AttackRunStatus], organization_id: str | None = None
    ) -> list[AttackRun]:
        """Find all attack runs with the given statuses.

        Args:
            statuses: List of statuses to filter by.
            organization_id: Optional Clerk organization ID for tenant isolation.
                If None, returns all matching attack runs (for internal use).

        Returns:
            List of matching attack runs.
        """
        query: dict = {"status": {"$in": [s.value for s in statuses]}}
        if organization_id:
            query["organization_id"] = organization_id

        cursor = self._collection.find(query)
        docs = await cursor.to_list(length=None)
        return [AttackRun.from_dict(doc) for doc in docs]

    async def list_by_organization(
        self,
        organization_id: str,
        workspace_id: str | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[AttackRun], int]:
        """List attack runs for an organization with pagination and filters.

        Args:
            organization_id: Clerk organization ID.
            workspace_id: Optional workspace ID filter.
            status: Optional status filter.
            skip: Number of documents to skip.
            limit: Maximum number of documents to return.

        Returns:
            Tuple of (list of attack runs, total count).
        """
        query: dict = {"organization_id": organization_id}
        if workspace_id:
            query["workspace_id"] = workspace_id
        if status:
            query["status"] = status

        total = await self._collection.count_documents(query)
        cursor = (
            self._collection.find(query)
            .sort("created_at", -1)
            .skip(skip)
            .limit(limit)
        )
        docs = await cursor.to_list(length=limit)
        return [AttackRun.from_dict(doc) for doc in docs], total
