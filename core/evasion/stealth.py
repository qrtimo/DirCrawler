"""
DirCrawler - Stealth & Behavioral Pacing Engine
Handles human-like delay distributions (Long-Tail) and User-Agent rotation.
NOTE: User-Agents here are strictly for the Playwright fallback engine. 
The curl_cffi engine auto-generates its own perfect UAs based on the TLS profile.
"""
import asyncio
import random
import time
from typing import Dict, Any, List

class StealthManager:
    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the stealth manager with behavioral pacing and UA settings.
        :param config: The loaded configuration dictionary.
        """
        stealth_config = config.get('stealth', {})
        
        # Pacing configuration
        self.delay_min = stealth_config.get('delay_min', 1.0)
        self.delay_max = stealth_config.get('delay_max', 3.0)
        
        # User-Agent pool (Primarily for Playwright context initialization)
        self.user_agents: List[str] = stealth_config.get('user_agents', [])
        
        # Fallback UA if the config list is somehow empty
        self.fallback_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

    def _calculate_human_delay(self) -> float:
        """
        Calculates a delay using a Long-Tail distribution to mimic human behavior.
        80% of the time: Normal reading/clicking speed (min to max).
        20% of the time: "Long-tail" pause (reading a long article, getting distracted).
        
        :return: The calculated delay in seconds.
        """
        # 80% chance of a standard, quick navigation delay
        if random.random() < 0.80:
            return random.uniform(self.delay_min, self.delay_max)
        
        # 20% chance of a "long-tail" pause (up to 3x the max delay)
        # This breaks the uniform distribution and defeats behavioral WAF analysis.
        long_pause_max = self.delay_max * 3.0
        return random.uniform(self.delay_max, long_pause_max)

    async def apply_async_delay(self):
        """
        Applies the human-like delay asynchronously. 
        MUST be used in the async engines (http_engine, browser_engine) 
        to avoid blocking the event loop.
        """
        delay = self._calculate_human_delay()
        await asyncio.sleep(delay)

    def apply_sync_delay(self):
        """
        Applies the human-like delay synchronously. 
        Used only in synchronous contexts (like initial setup or file parsing).
        """
        delay = self._calculate_human_delay()
        time.sleep(delay)

    def get_random_user_agent(self) -> str:
        """
        Returns a random User-Agent from the config pool.
        CRITICAL: This is ONLY used for the Playwright browser context.
        Do NOT manually inject this into curl_cffi requests, as it will 
        override the library's auto-generated, perfectly matched headers 
        and trigger the WAF's "Frankenstein" mismatch detection.
        
        :return: A random User-Agent string.
        """
        if not self.user_agents:
            return self.fallback_ua
            
        return random.choice(self.user_agents)

    def get_stealth_stats(self) -> Dict[str, float]:
        """Returns current stealth configuration for UI/Logging purposes."""
        return {
            "delay_min": self.delay_min,
            "delay_max": self.delay_max,
            "long_tail_multiplier": 3.0,
            "ua_pool_size": len(self.user_agents)
        }
