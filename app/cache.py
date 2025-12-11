"""Simple in-memory cache with timestamp tracking."""
import time
from typing import Optional, Any
from threading import Lock


class Cache:
    """Thread-safe in-memory cache with TTL."""
    
    def __init__(self, ttl_seconds: int = 300):
        """
        Initialize cache with TTL.
        
        Args:
            ttl_seconds: Time to live in seconds (default: 300 = 5 minutes)
        """
        self.ttl_seconds = ttl_seconds
        self._data: Optional[Any] = None
        self._timestamp: Optional[float] = None
        self._lock = Lock()
    
    def get(self) -> Optional[Any]:
        """
        Get cached data if still valid.
        
        Returns:
            Cached data if valid, None otherwise
        """
        with self._lock:
            if self._data is None or self._timestamp is None:
                return None
            
            elapsed = time.time() - self._timestamp
            if elapsed >= self.ttl_seconds:
                # Cache expired
                self._data = None
                self._timestamp = None
                return None
            
            return self._data
    
    def set(self, data: Any) -> None:
        """
        Store data in cache with current timestamp.
        
        Args:
            data: Data to cache
        """
        with self._lock:
            self._data = data
            self._timestamp = time.time()
    
    def clear(self) -> None:
        """Clear the cache."""
        with self._lock:
            self._data = None
            self._timestamp = None


# Global cache instance
uptime_cache = Cache(ttl_seconds=300)

