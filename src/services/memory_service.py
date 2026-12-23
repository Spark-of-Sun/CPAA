"""Mem0 Memory Service for agent long-term memory"""
import os
import asyncio
import threading
import time
from typing import Optional, List, Dict
import httpx
from mem0 import MemoryClient
from mem0.exceptions import MemoryNotFoundError

TIMEOUT = 10  # seconds; a chat reply waits for the memory search


class MemoryService:
    """
    Mem0 integration for agent memory.
    Stores and retrieves user-specific memories for personalized responses.
    """
    
    def __init__(self):
        self.client: Optional[MemoryClient] = None
        self._lock = threading.Lock()
        self._retry_at = 0.0
    
    def _connect(self):
        with self._lock:
            if self.client:
                return self.client
            api_key = os.getenv("MEM0_API_KEY")
            if not api_key:
                return None
            if time.monotonic() < self._retry_at:
                raise ConnectionError("Mem0 was unreachable a moment ago")
            try:
                self.client = MemoryClient(api_key=api_key, client=httpx.Client(timeout=TIMEOUT))
            except Exception:
                self._retry_at = time.monotonic() + 30
                raise
            print("Mem0 memory client initialized")
            return self.client

    async def ready(self) -> Optional[MemoryClient]:
        """The client, connected on first use: Mem0 being down must not stop the app from starting.
        None when memory isn't set up; raises when Mem0 can't be reached."""
        return self.client or await asyncio.to_thread(self._connect)

    async def store_memory(
        self,
        user_id: str,
        content: str,
        metadata: Optional[Dict] = None
    ) -> Optional[str]:
        """Store a memory for a user without blocking event loop"""
        try:
            client = await self.ready()
            if not client:
                return None
            messages = [{"role": "user", "content": content}]
            result = await asyncio.to_thread(
                client.add,
                messages=messages,
                user_id=user_id,
                metadata=metadata or {},
                # Keep the text as written and wait for it. By default Mem0 only queues the
                # save, so the memory is missing from the list for a while.
                infer=False,
                async_mode=False,
            )
            return result
        except Exception as e:
            print(f"Error storing memory: {e}")
            return None
    
    async def search_memories(
        self,
        user_id: str,
        query: str,
        limit: int = 5,
        strict: bool = False
    ) -> List[Dict]:
        """Search memories relevant to a query. Chat carries on without them if Mem0 fails;
        strict=True raises instead, so the dashboard can say so."""
        try:
            client = await self.ready()
            if not client:
                return []
            results = await asyncio.to_thread(
                client.search,
                query=query,
                filters={"user_id": user_id},
                top_k=limit
            )
            return results.get("results", []) if isinstance(results, dict) else results
        except Exception as e:
            print(f"WARNING: Memory search failed: {type(e).__name__}")
            if strict:
                raise
            return []
    
    async def get_all_memories(self, user_id: str) -> List[Dict]:
        """Get all memories for a user. Raises if Mem0 can't be reached."""
        try:
            client = await self.ready()
            if not client:
                return []
            # mem0ai>=1.0 (v2 API) requires filters instead of a bare user_id
            results = await asyncio.to_thread(client.get_all, filters={"user_id": user_id})
            mem_list = results.get("results", []) if isinstance(results, dict) else results
            return mem_list
        except Exception as e:
            print(f"ERROR: Could not load memories: {type(e).__name__}")
            raise
    
    async def delete_memory(self, memory_id: str, user_id: str) -> bool:
        """Delete one of this user's memories. False if it isn't theirs; raises if Mem0 can't be reached."""
        try:
            client = await self.ready()
            if not client:
                return False
            mem = await asyncio.to_thread(client.get, memory_id)
            if (mem or {}).get("user_id") != user_id:
                return False
            await asyncio.to_thread(client.delete, memory_id=memory_id)
            return True
        except Exception as e:
            if isinstance(e, MemoryNotFoundError):
                return False
            print(f"ERROR: Could not delete a memory: {type(e).__name__}")
            raise
    
    async def delete_all_memories(self, user_id: str) -> bool:
        """Delete all memories for a user"""
        try:
            client = await self.ready()
            if not client:
                return False
            await asyncio.to_thread(client.delete_all, user_id=user_id)
            return True
        except Exception as e:
            print(f"Error deleting all memories: {e}")
            return False
    
    def get_memory_context(self, memories: List[Dict]) -> str:
        """Format memories as context for the agent"""
        if not memories:
            return ""
        
        context_parts = ["## User Memory Context:"]
        for mem in memories:
            memory_text = mem.get("memory", mem.get("text", ""))
            if memory_text:
                context_parts.append(f"- {memory_text}")
        
        return "\n".join(context_parts)


memory_service = MemoryService()
