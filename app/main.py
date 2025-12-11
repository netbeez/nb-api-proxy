"""FastAPI application for NetBeez uptime proxy."""
import os
import logging
import time
from typing import List
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.models import TargetUptime, Destination
from app.netbeez_client import NetBeezClient
from app.cache import uptime_cache

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="NetBeez Uptime API Proxy", version="1.0.0")

# Environment variables
NB_API_KEY = os.getenv("NB_API_KEY")
TARGET_NAMES_STR = os.getenv("TARGET_NAMES", "")
HOSTNAME = os.getenv("HOSTNAME")

# Validate environment variables
if not NB_API_KEY:
    raise ValueError("NB_API_KEY environment variable is required")
if not HOSTNAME:
    raise ValueError("HOSTNAME environment variable is required")
if not TARGET_NAMES_STR:
    raise ValueError("TARGET_NAMES environment variable is required")

# Parse target names
TARGET_NAMES = [name.strip() for name in TARGET_NAMES_STR.split(",") if name.strip()]

# Initialize NetBeez client
netbeez_client = NetBeezClient(hostname=HOSTNAME, api_key=NB_API_KEY)


def fetch_uptime_data() -> List[TargetUptime]:
    """
    Fetch and calculate uptime data from NetBeez API.
    
    Returns:
        List of TargetUptime objects
    """
    logger.info(f"Fetching uptime data for targets: {TARGET_NAMES}")
    
    # Get targets
    targets_dict = netbeez_client.get_targets(TARGET_NAMES)
    
    if not targets_dict:
        logger.warning("No targets found")
        return []
    
    # Collect all ping template IDs
    template_to_target = {}  # Map template_id -> (target_name, template)
    all_template_ids = []
    
    for target_name, target in targets_dict.items():
        ping_templates = netbeez_client.extract_ping_templates(target)
        for template in ping_templates:
            template_to_target[template.id] = (target_name, template)
            all_template_ids.append(template.id)
    
    if not all_template_ids:
        logger.warning("No ping templates found in targets")
        return []
    
    # Calculate 24 hours ago timestamp (in milliseconds)
    now_ms = int(time.time() * 1000)
    twenty_four_hours_ms = 24 * 60 * 60 * 1000
    start_timestamp = now_ms - twenty_four_hours_ms
    
    # Get ping results
    ping_results = netbeez_client.get_ping_results(
        template_ids=all_template_ids,
        start_timestamp=start_timestamp
    )
    
    # Group results by template ID
    results_by_template: dict[str, List] = {}
    for result in ping_results:
        template_id = result.test_template_id
        if template_id not in results_by_template:
            results_by_template[template_id] = []
        results_by_template[template_id].append(result)
    
    logger.debug(
        f"Grouped {len(ping_results)} results into {len(results_by_template)} templates. "
        f"Total templates requested: {len(all_template_ids)}"
    )
    
    # Build response structure
    target_uptimes: dict[str, TargetUptime] = {}
    
    for template_id, results in results_by_template.items():
        if template_id not in template_to_target:
            logger.warning(f"Template {template_id} not found in template_to_target mapping")
            continue
        
        target_name, template = template_to_target[template_id]
        
        # Calculate uptime
        logger.debug(f"Calculating uptime for template {template_id} ({template.name}) in target {target_name}")
        uptime = netbeez_client.calculate_uptime(results)
        
        # Get destination name and address
        dest_name = template.name or f"{target_name}-{template_id}"
        dest_address = template.address or "unknown"
        
        # Add to target
        if target_name not in target_uptimes:
            target_uptimes[target_name] = TargetUptime(
                target_name=target_name,
                destinations=[]
            )
        
        target_uptimes[target_name].destinations.append(
            Destination(
                name=dest_name,
                address=dest_address,
                uptime=uptime
            )
        )
    
    # Convert to list
    result_list = list(target_uptimes.values())
    
    # Log summary statistics
    total_destinations = sum(len(target.destinations) for target in result_list)
    logger.info(
        f"Calculated uptime for {len(result_list)} targets with {total_destinations} destinations. "
        f"Total ping results processed: {len(ping_results)}"
    )
    
    return result_list


@app.get("/")
async def root():
    """Root endpoint."""
    return {"message": "NetBeez Uptime API Proxy", "endpoint": "/uptime.json"}


@app.get("/uptime.json")
async def get_uptime() -> JSONResponse:
    """
    Get uptime data for all configured targets.
    
    Returns cached data if available and fresh (< 5 minutes old),
    otherwise fetches fresh data from NetBeez API.
    """
    try:
        # Check cache first
        cached_data = uptime_cache.get()
        if cached_data is not None:
            logger.info("Returning cached uptime data")
            return JSONResponse(content=cached_data)
        
        # Fetch fresh data
        logger.info("Cache expired or empty, fetching fresh data")
        uptime_data = fetch_uptime_data()
        
        # Convert to dict for JSON serialization
        response_data = [item.model_dump() for item in uptime_data]
        
        # Cache the result
        uptime_cache.set(response_data)
        
        return JSONResponse(content=response_data)
    
    except Exception as e:
        logger.error(f"Error in get_uptime: {e}", exc_info=True)
        # Return empty array on error (as per plan: log and continue)
        return JSONResponse(content=[], status_code=200)


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

