"""NetBeez API client for fetching targets and ping results."""
import os
import logging
import time
from typing import List, Dict, Optional
import httpx
from app.models import Target, TestTemplate, PingResult

logger = logging.getLogger(__name__)


class NetBeezClient:
    """Client for interacting with NetBeez API."""
    
    def __init__(self, hostname: str, api_key: str):
        """
        Initialize NetBeez client.
        
        Args:
            hostname: NetBeez server hostname
            api_key: NetBeez API key
        """
        self.hostname = hostname.rstrip('/')
        self.api_key = api_key
        self.base_url = f"https://{hostname}"
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
    
    def get_targets(self, target_names: List[str]) -> Dict[str, Target]:
        """
        Fetch target information for given target names.
        
        Args:
            target_names: List of target names to fetch
            
        Returns:
            Dictionary mapping target name to Target object
        """
        targets_dict = {}
        target_names_set = set(target_names)
        
        try:
            # Fetch all targets with test_templates included (JSON:API format)
            url = f"{self.base_url}/targets.json"
            params = {"include": "test_templates"}
            response = httpx.get(url, headers=self.headers, params=params, timeout=30.0)
            response.raise_for_status()
            
            data = response.json()
            
            # Handle JSON:API format - could be single object or array
            targets_data = []
            if "data" in data:
                if isinstance(data["data"], list):
                    targets_data = data["data"]
                else:
                    targets_data = [data["data"]]
            
            # Build map of included test_templates by ID
            included_map = {}
            for item in data.get("included", []):
                if item.get("type") == "test_template":
                    template_id = item.get("id")
                    included_map[template_id] = item
            
            # Process targets and filter by name
            for target_item in targets_data:
                if target_item.get("type") != "target":
                    continue
                
                attributes = target_item.get("attributes", {})
                current_target_name = attributes.get("name")
                
                if current_target_name not in target_names_set:
                    continue
                
                # Get test_template IDs from relationships
                relationships = target_item.get("relationships", {})
                test_templates_rel = relationships.get("test_templates", {}).get("data", [])
                
                test_templates = []
                for template_ref in test_templates_rel:
                    template_id = template_ref.get("id")
                    if template_id in included_map:
                        template_data = included_map[template_id]
                        template_attrs = template_data.get("attributes", {})
                        template_rels = template_data.get("relationships", {})
                        
                        # Get test_type id from relationships
                        test_type_data = template_rels.get("test_type", {}).get("data", {})
                        test_type_id = test_type_data.get("id") if isinstance(test_type_data, dict) else None
                        
                        template = TestTemplate(
                            id=str(template_id),
                            test_type_id=str(test_type_id) if test_type_id else None,
                            name=template_attrs.get("label"),
                            address=template_attrs.get("target")
                        )
                        test_templates.append(template)
                
                targets_dict[current_target_name] = Target(
                    name=current_target_name,
                    test_templates=test_templates
                )
            
            logger.info(f"Fetched {len(targets_dict)} targets from NetBeez API")
            
        except Exception as e:
            logger.error(f"Error fetching targets: {e}", exc_info=True)
        
        return targets_dict
    
    def extract_ping_templates(self, target: Target) -> List[TestTemplate]:
        """
        Extract ping test templates from a target.
        
        Args:
            target: Target object
            
        Returns:
            List of TestTemplate objects with test_type_id="1" (ping)
        """
        return [
            template for template in target.test_templates
            if template.test_type_id == "1"  # Test type ID "1" is ping
        ]
    
    def get_ping_results(
        self,
        template_ids: List[str],
        start_timestamp: int,
        page_limit: int = 1000
    ) -> List[PingResult]:
        """
        Fetch ping results for given template IDs with pagination.
        
        Args:
            template_ids: List of test template IDs
            start_timestamp: Start timestamp (milliseconds since epoch)
            page_limit: Number of results per page
            
        Returns:
            List of PingResult objects
        """
        if not template_ids:
            return []
        
        all_results = []
        page_offset = 1  # NetBeez API uses 1-based page offset (not record offset)
        
        try:
            while True:
                # Build query parameters
                template_ids_str = ",".join(map(str, template_ids))
                params = {
                    "filter[test_templates]": template_ids_str,
                    "filter[ts][operator]": ">=",
                    "filter[ts][value]": str(start_timestamp),
                    "page[offset]": str(page_offset),
                    "page[limit]": str(page_limit),
                    "order[attributes]": "ts",
                    "order[direction]": "asc"
                }
                
                logger.debug(f"Fetching page {page_offset} with limit {page_limit}")
                
                url = f"{self.base_url}/nb_tests/ping/results"
                response = httpx.get(url, headers=self.headers, params=params, timeout=60.0)
                response.raise_for_status()
                
                data = response.json()
                
                # Handle JSON:API format or direct results format
                results = []
                if "data" in data:
                    # JSON:API format
                    if isinstance(data["data"], list):
                        results = data["data"]
                    else:
                        results = [data["data"]]
                elif "results" in data:
                    # Direct results format
                    results = data["results"]
                elif isinstance(data, list):
                    # Direct array format
                    results = data
                
                logger.debug(f"Page {page_offset}: fetched {len(results)} results")
                
                for result_data in results:
                    # Handle JSON:API format (attributes in nested object)
                    if "attributes" in result_data:
                        attrs = result_data["attributes"]
                        # Get test_template_id from relationships.nb_test_template
                        test_template_id = None
                        if "relationships" in result_data:
                            nb_test_template_rel = result_data["relationships"].get("nb_test_template", {}).get("data", {})
                            if isinstance(nb_test_template_rel, dict):
                                test_template_id = nb_test_template_rel.get("id")
                        
                        # Determine if there's an error (error_code is not null)
                        error_code = attrs.get("error_code")
                        has_error = error_code is not None
                        
                        result = PingResult(
                            test_template_id=str(test_template_id) if test_template_id else "",
                            ts=attrs.get("ts", 0),
                            value=attrs.get("value") if not has_error else None,
                            error=str(error_code) if has_error else None
                        )
                    else:
                        # Direct format (fallback)
                        test_template_id = result_data.get("test_template_id")
                        if not test_template_id and "test_template" in result_data:
                            test_template_obj = result_data["test_template"]
                            if isinstance(test_template_obj, dict):
                                test_template_id = test_template_obj.get("id")
                        
                        result = PingResult(
                            test_template_id=str(test_template_id) if test_template_id else "",
                            ts=result_data.get("ts") or result_data.get("timestamp", 0),
                            value=result_data.get("value"),
                            error=result_data.get("error")
                        )
                    
                    if result.test_template_id:  # Only add if we have a valid template ID
                        all_results.append(result)
                
                # Check pagination using meta.page.next
                meta = data.get("meta", {})
                page_info = meta.get("page", {})
                has_next_page = page_info.get("next", False)
                
                if not has_next_page:
                    logger.debug(f"No more pages, stopping at page {page_offset}")
                    break
                
                # Increment page offset (not record offset)
                page_offset += 1
                
                # Safety limit to prevent infinite loops (max 1000 pages)
                if page_offset > 1000:
                    logger.warning(f"Reached pagination limit (1000 pages), stopping at {len(all_results)} results")
                    break
            
            # Log detailed statistics
            total_value_points = sum(1 for r in all_results if r.value is not None)
            total_error_points = sum(1 for r in all_results if r.error is not None)
            logger.info(
                f"Fetched {len(all_results)} ping results for {len(template_ids)} templates: "
                f"value_points={total_value_points}, error_points={total_error_points}, "
                f"total={len(all_results)}"
            )
            
            # Log per-template counts
            template_counts = {}
            for result in all_results:
                tid = result.test_template_id
                if tid not in template_counts:
                    template_counts[tid] = {"total": 0, "values": 0, "errors": 0}
                template_counts[tid]["total"] += 1
                if result.value is not None:
                    template_counts[tid]["values"] += 1
                if result.error is not None:
                    template_counts[tid]["errors"] += 1
            
            for tid, counts in template_counts.items():
                logger.debug(
                    f"Template {tid}: total={counts['total']}, values={counts['values']}, "
                    f"errors={counts['errors']}"
                )
            
        except Exception as e:
            logger.error(f"Error fetching ping results: {e}", exc_info=True)
        
        return all_results
    
    def calculate_uptime(self, results: List[PingResult]) -> float:
        """
        Calculate uptime percentage from ping results.
        
        Args:
            results: List of PingResult objects
            
        Returns:
            Uptime percentage (0.0 to 1.0)
        """
        if not results:
            logger.debug("calculate_uptime: No results provided, returning 0.0")
            return 0.0
        
        value_points = sum(1 for r in results if r.value is not None)
        error_points = sum(1 for r in results if r.error is not None)
        
        total_points = value_points + error_points
        if total_points == 0:
            logger.debug("calculate_uptime: Total points is 0, returning 0.0")
            return 0.0
        
        uptime = value_points / total_points
        logger.debug(
            f"calculate_uptime: value_points={value_points}, error_points={error_points}, "
            f"total_points={total_points}, uptime={uptime:.4f} ({uptime*100:.2f}%)"
        )
        return uptime

