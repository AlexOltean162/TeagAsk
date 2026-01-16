"""
Redis-based task state persistence.

Stores background task status in Redis for persistence across restarts.
"""

import json
import logging
from typing import Optional
from datetime import datetime

import redis.asyncio as redis

from config import get_admin_settings

logger = logging.getLogger(__name__)
settings = get_admin_settings()


class TaskStore:
    """Redis-backed task state storage."""
    
    def __init__(self, redis_url: Optional[str] = None):
        """
        Initialize task store.
        
        Args:
            redis_url: Redis connection URL. Uses settings if not provided.
        """
        self._redis_url = redis_url or settings.redis_url
        self._prefix = settings.redis_task_prefix
        self._ttl = settings.redis_task_ttl
        self._redis: Optional[redis.Redis] = None
    
    async def connect(self):
        """Establish Redis connection."""
        if self._redis is None:
            self._redis = await redis.from_url(
                self._redis_url,
                encoding="utf-8",
                decode_responses=True
            )
            logger.info("Connected to Redis for task storage")
    
    async def disconnect(self):
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._redis = None
            logger.info("Disconnected from Redis")
    
    def _task_key(self, task_id: str) -> str:
        """Generate Redis key for a task."""
        return f"{self._prefix}{task_id}"
    
    async def save_task(
        self,
        task_id: str,
        status: dict,
        ttl: Optional[int] = None
    ) -> bool:
        """
        Save task status to Redis.
        
        Args:
            task_id: Unique task identifier
            status: Task status dict to store
            ttl: Time-to-live in seconds (uses default if not provided)
            
        Returns:
            True if saved successfully
        """
        if not self._redis:
            await self.connect()
        
        try:
            key = self._task_key(task_id)
            status["updated_at"] = datetime.utcnow().isoformat()
            
            await self._redis.setex(
                key,
                ttl or self._ttl,
                json.dumps(status)
            )
            return True
        except Exception as e:
            logger.error(f"Failed to save task {task_id}: {e}")
            return False
    
    async def get_task(self, task_id: str) -> Optional[dict]:
        """
        Get task status from Redis.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task status dict or None if not found
        """
        if not self._redis:
            await self.connect()
        
        try:
            key = self._task_key(task_id)
            data = await self._redis.get(key)
            return json.loads(data) if data else None
        except Exception as e:
            logger.error(f"Failed to get task {task_id}: {e}")
            return None
    
    async def delete_task(self, task_id: str) -> bool:
        """
        Delete task from Redis.
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if deleted
        """
        if not self._redis:
            await self.connect()
        
        try:
            key = self._task_key(task_id)
            await self._redis.delete(key)
            return True
        except Exception as e:
            logger.error(f"Failed to delete task {task_id}: {e}")
            return False
    
    async def list_tasks(
        self,
        status_filter: Optional[str] = None
    ) -> list[dict]:
        """
        List all tasks from Redis.
        
        Args:
            status_filter: Optional status to filter by
            
        Returns:
            List of task status dicts
        """
        if not self._redis:
            await self.connect()
        
        try:
            # Get all task keys
            pattern = f"{self._prefix}*"
            keys = []
            async for key in self._redis.scan_iter(match=pattern):
                keys.append(key)
            
            if not keys:
                return []
            
            # Get all task data
            tasks = []
            for key in keys:
                data = await self._redis.get(key)
                if data:
                    task = json.loads(data)
                    # Extract task_id from key
                    task_id = key.replace(self._prefix, "")
                    task["task_id"] = task_id
                    
                    # Apply filter if provided
                    if status_filter is None or task.get("status") == status_filter:
                        tasks.append(task)
            
            # Sort by updated_at, newest first
            tasks.sort(
                key=lambda x: x.get("updated_at", ""),
                reverse=True
            )
            
            return tasks
        except Exception as e:
            logger.error(f"Failed to list tasks: {e}")
            return []
    
    async def update_task_progress(
        self,
        task_id: str,
        progress: int,
        total: int,
        message: str = ""
    ) -> bool:
        """
        Update task progress.
        
        Args:
            task_id: Task identifier
            progress: Current progress count
            total: Total items
            message: Optional status message
            
        Returns:
            True if updated successfully
        """
        task = await self.get_task(task_id)
        if not task:
            return False
        
        task["progress"] = progress
        task["total"] = total
        if message:
            task["message"] = message
        
        return await self.save_task(task_id, task)
    
    async def mark_task_completed(
        self,
        task_id: str,
        details: Optional[dict] = None
    ) -> bool:
        """
        Mark a task as completed.
        
        Args:
            task_id: Task identifier
            details: Optional completion details
            
        Returns:
            True if updated successfully
        """
        task = await self.get_task(task_id)
        if not task:
            return False
        
        task["status"] = "completed"
        task["completed_at"] = datetime.utcnow().isoformat()
        if details:
            task["details"] = details
        
        return await self.save_task(task_id, task)
    
    async def mark_task_failed(
        self,
        task_id: str,
        error: str
    ) -> bool:
        """
        Mark a task as failed.
        
        Args:
            task_id: Task identifier
            error: Error message
            
        Returns:
            True if updated successfully
        """
        task = await self.get_task(task_id)
        if not task:
            return False
        
        task["status"] = "failed"
        task["error"] = error
        task["failed_at"] = datetime.utcnow().isoformat()
        
        return await self.save_task(task_id, task)


# Global task store instance
_task_store: Optional[TaskStore] = None


async def get_task_store() -> TaskStore:
    """Get or create the global task store instance."""
    global _task_store
    if _task_store is None:
        _task_store = TaskStore()
        await _task_store.connect()
    return _task_store
