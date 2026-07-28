import json
import logging
import urllib.request
import urllib.error
from decouple import config

logger = logging.getLogger(__name__)


def get_deepidv_config():
    """Retrieve deepidv API configuration from environment variables."""
    api_key = config('DEEPIDV_API_KEY', default='')
    workflow_id = config('DEEPIDV_WORKFLOW_ID', default='')
    base_url = config('DEEPIDV_BASE_URL', default='https://api.deepidv.com').rstrip('/')
    return {
        'api_key': api_key,
        'workflow_id': workflow_id,
        'base_url': base_url,
    }


def create_deepidv_kyc_session(user_id, email, full_name=''):
    """
    Create a deepidv KYC onboarding verification session for a user.

    Parameters:
    - user_id: The application user ID (string or int)
    - email: User's email address
    - full_name: User's full name

    Returns:
    - dict with session_id, verification_url, and status
    """
    cfg = get_deepidv_config()
    api_key = cfg['api_key']
    workflow_id = cfg['workflow_id']
    base_url = cfg['base_url']

    # Split full name into first and last name if available
    name_parts = (full_name or '').strip().split(maxsplit=1)
    first_name = name_parts[0] if name_parts else ''
    last_name = name_parts[1] if len(name_parts) > 1 else ''

    payload = {
        'external_id': str(user_id),
        'email': email,
    }
    if first_name:
        payload['first_name'] = first_name
    if last_name:
        payload['last_name'] = last_name
    if workflow_id:
        payload['workflow_id'] = workflow_id

    if not api_key:
        logger.info("DEEPIDV_API_KEY not configured. Generated placeholder deepidv session for user %s.", user_id)
        placeholder_session_id = f"session_mock_{user_id}"
        return {
            'session_id': placeholder_session_id,
            'verification_url': f"https://verify.deepidv.com/{placeholder_session_id}",
            'status': 'pending',
            'is_mock': True,
        }

    url = f"{base_url}/v1/sessions"
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
        'User-Agent': 'deepidv-Django-AuthService/1.0',
    }

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_body = response.read().decode('utf-8')
            res_data = json.loads(res_body)
            return {
                'session_id': res_data.get('session_id') or res_data.get('id'),
                'verification_url': res_data.get('verification_url'),
                'status': res_data.get('status', 'pending'),
                'is_mock': False,
            }
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, Exception) as e:
        logger.error("Failed to create deepidv verification session for user %s: %s", user_id, str(e))
        # Fallback to pending state with fallback session identifier
        fallback_session_id = f"session_pending_{user_id}"
        return {
            'session_id': fallback_session_id,
            'verification_url': f"https://verify.deepidv.com/{fallback_session_id}",
            'status': 'pending',
            'is_mock': True,
            'error': str(e),
        }
