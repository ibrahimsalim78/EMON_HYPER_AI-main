"""
Cache Manager - Caching system for predictions
"""

import logging
from typing import Dict, Any, Optional, Callable, List, Tuple
import threading
import time
import pickle
import os
from pathlib import Path


class CacheManager:
    """
    Cache manager for predictions and expensive computations
    Implements LRU (Least Recently Used) eviction policy
    """
    
    def __init__(self, max_size: int = 1000):
        """
        Initialize cache manager
        
        Args:
            max_size: Maximum number of items in cache
        """
        self.logger = logging.getLogger(__name__)
        self.max_size = max_size
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.access_times: Dict[str, float] = {}
        self.hit_count = 0
        self.miss_count = 0
        self._lock = threading.RLock()
        
        self.logger.info(f"CacheManager initialized with max_size={max_size}")
    
    def get(self, key: str) -> Optional[Dict[str, Any]]:
        """
        Get value from cache
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if not found
        """
        with self._lock:
            if key in self.cache:
                # Check if expired (if TTL was set)
                cache_entry = self.cache[key]
                
                # Update access time
                self.access_times[key] = time.time()
                self.hit_count += 1
                
                self.logger.debug(f"Cache hit: {key}")
                return cache_entry.get('value')
            else:
                self.miss_count += 1
                self.logger.debug(f"Cache miss: {key}")
                return None
    
    def set(self, key: str, value: Dict[str, Any], ttl: int = 300):
        """
        Set value in cache with optional TTL
        
        Args:
            key: Cache key
            value: Value to cache
            ttl: Time to live in seconds (default: 300)
        """
        with self._lock:
            # Evict if cache is full
            if len(self.cache) >= self.max_size and key not in self.cache:
                self._evict_oldest()
            
            # Store with metadata
            self.cache[key] = {
                'value': value,
                'created_at': time.time(),
                'ttl': ttl,
                'expires_at': time.time() + ttl if ttl else None
            }
            self.access_times[key] = time.time()
            
            self.logger.debug(f"Cache set: {key} (TTL: {ttl}s)")
    
    def delete(self, key: str) -> bool:
        """
        Delete a key from cache
        
        Args:
            key: Cache key
            
        Returns:
            True if key was deleted, False if not found
        """
        with self._lock:
            if key in self.cache:
                del self.cache[key]
                del self.access_times[key]
                self.logger.debug(f"Cache delete: {key}")
                return True
            return False
    
    def _evict_oldest(self):
        """Evict the least recently used cache entry"""
        if not self.access_times:
            return
        
        # Find oldest accessed key
        oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
        
        del self.cache[oldest_key]
        del self.access_times[oldest_key]
        
        self.logger.debug(f"Evicted oldest key: {oldest_key}")
    
    def _cleanup_expired(self):
        """Remove expired entries"""
        with self._lock:
            current_time = time.time()
            expired_keys = []
            
            for key, entry in self.cache.items():
                expires_at = entry.get('expires_at')
                if expires_at and current_time > expires_at:
                    expired_keys.append(key)
            
            for key in expired_keys:
                del self.cache[key]
                del self.access_times[key]
            
            if expired_keys:
                self.logger.info(f"Cleaned up {len(expired_keys)} expired entries")
    
    def size(self) -> int:
        """Get current cache size"""
        with self._lock:
            return len(self.cache)
    
    def clear(self):
        """Clear all cache entries"""
        with self._lock:
            self.cache.clear()
            self.access_times.clear()
            self.hit_count = 0
            self.miss_count = 0
            self.logger.info("Cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get cache statistics
        
        Returns:
            Dictionary with cache statistics
        """
        with self._lock:
            total_requests = self.hit_count + self.miss_count
            hit_rate = self.hit_count / total_requests if total_requests > 0 else 0.0
            
            return {
                'size': len(self.cache),
                'max_size': self.max_size,
                'hit_count': self.hit_count,
                'miss_count': self.miss_count,
                'hit_rate': hit_rate,
                'total_requests': total_requests,
            }
    
    def save_to_disk(self, path: str = "cache/predictions/cache.pkl"):
        """
        Save cache to disk
        
        Args:
            path: File path to save cache
        """
        try:
            # Create directory if not exists
            cache_dir = os.path.dirname(path)
            if cache_dir:
                os.makedirs(cache_dir, exist_ok=True)
            
            with self._lock:
                with open(path, 'wb') as f:
                    pickle.dump({
                        'cache': self.cache,
                        'access_times': self.access_times,
                        'hit_count': self.hit_count,
                        'miss_count': self.miss_count,
                    }, f)
                
                self.logger.info(f"Cache saved to disk: {len(self.cache)} entries")
        
        except Exception as e:
            self.logger.error(f"Failed to save cache to disk: {e}")
    
    def load_from_disk(self, path: str = "cache/predictions/cache.pkl"):
        """
        Load cache from disk
        
        Args:
            path: File path to load cache from
        """
        try:
            if not os.path.exists(path):
                self.logger.info("No cache file found, starting with empty cache")
                return
            
            with self._lock:
                with open(path, 'rb') as f:
                    data = pickle.load(f)
                    
                self.cache = data.get('cache', {})
                self.access_times = data.get('access_times', {})
                self.hit_count = data.get('hit_count', 0)
                self.miss_count = data.get('miss_count', 0)
                
                # Clean up expired entries after loading
                self._cleanup_expired()
                
                self.logger.info(f"Cache loaded from disk: {len(self.cache)} entries")
        
        except Exception as e:
            self.logger.error(f"Failed to load cache from disk: {e}")
            self.clear()
    
    def health_check(self) -> bool:
        """
        Check if cache is healthy
        
        Returns:
            True if cache is functioning properly
        """
        try:
            # Test basic operations
            test_key = "__health_check__"
            test_value = {'test': True}
            
            self.set(test_key, test_value, ttl=1)
            result = self.get(test_key)
            self.delete(test_key)
            
            return result is not None
        
        except Exception as e:
            self.logger.error(f"Cache health check failed: {e}")
            return False
    
    def warm_cache(self, data: Dict[str, Dict[str, Any]], ttl: int = 300):
        """
        Pre-populate cache with data
        
        Args:
            data: Dictionary of key-value pairs to cache
            ttl: Time to live for all entries
        """
        with self._lock:
            for key, value in data.items():
                self.set(key, value, ttl=ttl)
            
            self.logger.info(f"Cache warmed with {len(data)} entries")
    
    def invalidate_pattern(self, pattern: str):
        """
        Invalidate all keys matching pattern
        
        Args:
            pattern: Pattern to match (supports * wildcard)
        """
        import re
        
        # Convert glob pattern to regex
        regex_pattern = pattern.replace('*', '.*')
        regex = re.compile(regex_pattern)
        
        with self._lock:
            keys_to_delete = [key for key in self.cache.keys() if regex.match(key)]
            
            for key in keys_to_delete:
                del self.cache[key]
                del self.access_times[key]
            
            if keys_to_delete:
                self.logger.info(f"Invalidated {len(keys_to_delete)} keys matching pattern: {pattern}")
    
    def get_or_compute(self, key: str, compute_func: Callable[[], Dict[str, Any]], ttl: int = 300) -> Dict[str, Any]:
        """
        Get from cache or compute and store
        
        Args:
            key: Cache key
            compute_func: Function to compute value if not cached
            ttl: Time to live
            
        Returns:
            Cached or computed value
        """
        # Try to get from cache
        value = self.get(key)
        
        if value is not None:
            return value
        
        # Compute value
        try:
            value = compute_func()
            self.set(key, value, ttl=ttl)
            return value
        except Exception as e:
            self.logger.error(f"Error computing value for key {key}: {e}")
            raise
    
    def get_memory_usage(self) -> Dict[str, Any]:
        """
        Estimate memory usage of cache
        
        Returns:
            Dictionary with memory statistics
        """
        import sys
        
        with self._lock:
            total_size = sys.getsizeof(self.cache)
            
            for key, value in self.cache.items():
                total_size += sys.getsizeof(key)
                total_size += sys.getsizeof(value)
            
            return {
                'total_bytes': total_size,
                'total_mb': total_size / (1024 * 1024),
                'num_entries': len(self.cache),
                'avg_entry_size': total_size / len(self.cache) if self.cache else 0,
            }
    
    def set_max_size(self, new_max_size: int):
        """
        Change maximum cache size
        
        Args:
            new_max_size: New maximum size
        """
        with self._lock:
            old_max = self.max_size
            self.max_size = new_max_size
            
            # Evict entries if over new limit
            while len(self.cache) > new_max_size:
                self._evict_oldest()
            
            self.logger.info(f"Max cache size changed from {old_max} to {new_max_size}")
    
    def get_oldest_entry(self) -> Optional[Tuple[str, float]]:
        """
        Get oldest cache entry
        
        Returns:
            Tuple of (key, access_time) or None
        """
        with self._lock:
            if not self.access_times:
                return None
            
            oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
            return (oldest_key, self.access_times[oldest_key])
    
    def get_newest_entry(self) -> Optional[Tuple[str, float]]:
        """
        Get newest cache entry
        
        Returns:
            Tuple of (key, access_time) or None
        """
        with self._lock:
            if not self.access_times:
                return None
            
            newest_key = max(self.access_times.keys(), key=lambda k: self.access_times[k])
            return (newest_key, self.access_times[newest_key])
    
    def get_keys(self) -> List[str]:
        """
        Get all cache keys
        
        Returns:
            List of cache keys
        """
        with self._lock:
            return list(self.cache.keys())
    
    def contains(self, key: str) -> bool:
        """
        Check if key exists in cache
        
        Args:
            key: Cache key
            
        Returns:
            True if key exists
        """
        return key in self.cache
    
    def get_entry_age(self, key: str) -> Optional[float]:
        """
        Get age of cache entry in seconds
        
        Args:
            key: Cache key
            
        Returns:
            Age in seconds or None if not found
        """
        with self._lock:
            if key not in self.cache:
                return None
            
            entry = self.cache[key]
            return time.time() - entry['created_at']
    
    def get_ttl_remaining(self, key: str) -> Optional[float]:
        """
        Get remaining TTL for entry
        
        Args:
            key: Cache key
            
        Returns:
            Remaining seconds or None
        """
        with self._lock:
            if key not in self.cache:
                return None
            
            entry = self.cache[key]
            expires_at = entry.get('expires_at')
            
            if expires_at is None:
                return None  # No TTL set
            
            remaining = expires_at - time.time()
            return max(0, remaining)
    
    def extend_ttl(self, key: str, additional_seconds: int) -> bool:
        """
        Extend TTL of an entry
        
        Args:
            key: Cache key
            additional_seconds: Seconds to add to TTL
            
        Returns:
            True if successful
        """
        with self._lock:
            if key not in self.cache:
                return False
            
            entry = self.cache[key]
            if entry.get('expires_at'):
                entry['expires_at'] += additional_seconds
                self.logger.debug(f"Extended TTL for {key} by {additional_seconds}s")
                return True
            
            return False
    
    def get_hit_rate(self) -> float:
        """
        Get cache hit rate
        
        Returns:
            Hit rate as percentage (0-100)
        """
        stats = self.get_stats()
        total = stats['total_requests']
        
        if total == 0:
            return 0.0
        
        return (stats['hit_count'] / total) * 100
    
    def reset_stats(self):
        """Reset hit/miss statistics"""
        with self._lock:
            self.hit_count = 0
            self.miss_count = 0
            self.logger.info("Cache statistics reset")
    
    def compact(self):
        """Remove expired entries and optimize cache"""
        with self._lock:
            self._cleanup_expired()
            self.logger.info("Cache compacted")
