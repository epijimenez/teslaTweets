"""
Minimal Tesla Fleet API client (https://developer.tesla.com/docs/fleet-api).

Replaces TeslaPy, which only supports the legacy Owner API
(owner-api.teslamotors.com). Only the read-only endpoints this project needs
are implemented: list vehicles, wake up, and vehicle data. None of these
require the Vehicle Command Proxy / virtual key.

Note: Fleet API usage is billed per request (data requests and wakes count
separately), so callers should fetch vehicle data once per run and reuse it.
"""
import logging
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests

AUTH_AUTHORIZE_URL = "https://auth.tesla.com/oauth2/v3/authorize"
AUTH_TOKEN_URL = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token"

REGION_BASE_URLS = {
    "na": "https://fleet-api.prd.na.vn.cloud.tesla.com",  # North America, Asia-Pacific (excl. China)
    "eu": "https://fleet-api.prd.eu.vn.cloud.tesla.com",  # Europe, Middle East, Africa
    "cn": "https://fleet-api.prd.cn.vn.cloud.tesla.cn",   # China
}

# vehicle_device_data: odometer, charge, climate. vehicle_location: GPS (drive_state lat/long).
# offline_access: issues a refresh token so the script can run unattended.
SCOPES = "openid offline_access vehicle_device_data vehicle_location"

# location_data must be requested explicitly or drive_state comes back without coordinates.
VEHICLE_DATA_ENDPOINTS = "charge_state;climate_state;drive_state;location_data;vehicle_state"

REQUEST_TIMEOUT = 30

APP_SETTINGS_HINT = (" Check the app on developer.tesla.com: OAuth Grant Type must include authorization code, the redirect URI must be listed under Allowed Redirect URI(s), and Fleet API scopes must include Vehicle Information and Vehicle Location.")


class FleetError(Exception):
    pass


def base_url_for(region):
    try:
        return REGION_BASE_URLS[region.lower()]
    except KeyError:
        raise FleetError(f"Unknown Tesla region '{region}'. Use one of: {', '.join(REGION_BASE_URLS)}")


def authorize_interactively(client_id, client_secret, redirect_uri, region):
    """
    One-time OAuth authorization-code flow. Prints a URL for the user to open,
    then exchanges the code from the redirected URL for tokens.
    :return: token response dict (access_token, refresh_token, expires_in, ...)
    """
    state = secrets.token_urlsafe(16)
    url = AUTH_AUTHORIZE_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
    })
    print("\nOpen this URL, sign in to your Tesla account and approve access:")
    print(url)
    print("\nYour browser will then be sent to your redirect URI (the page may fail to load - that's fine).")
    redirected = input("Paste the full URL from the browser's address bar: ").strip()

    query = parse_qs(urlparse(redirected).query)
    if query.get("state", [None])[0] != state:
        raise FleetError("OAuth state mismatch - paste the URL from this login attempt.")
    if "code" not in query:
        error = query.get("error_description", query.get("error", ["unknown error"]))[0]
        raise FleetError(f"No authorization code in URL ({error}).{APP_SETTINGS_HINT}")

    resp = requests.post(AUTH_TOKEN_URL, data={
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "code": query["code"][0],
        "audience": base_url_for(region),
        "redirect_uri": redirect_uri,
    }, timeout=REQUEST_TIMEOUT)
    if not resp.ok:
        raise FleetError(f"Token exchange failed [{resp.status_code}]: {resp.text}.{APP_SETTINGS_HINT}")
    return resp.json()


class FleetClient:
    def __init__(self, client_id, refresh_token, region, access_token=None, access_token_expires=0,
                 on_tokens_updated=None):
        """
        :param on_tokens_updated: callback(refresh_token, access_token, expires_at). Tesla refresh
            tokens are single-use, so the new one MUST be persisted or the next run can't authenticate.
        """
        self.client_id = client_id
        self.refresh_token = refresh_token
        self.base_url = base_url_for(region)
        self.access_token = access_token
        self.access_token_expires = float(access_token_expires or 0)
        self.on_tokens_updated = on_tokens_updated
        self.session = requests.Session()

    def _refresh(self):
        resp = requests.post(AUTH_TOKEN_URL, data={
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "refresh_token": self.refresh_token,
        }, timeout=REQUEST_TIMEOUT)
        if not resp.ok:
            raise FleetError(f"Token refresh failed [{resp.status_code}]: {resp.text}")
        tokens = resp.json()
        self.access_token = tokens["access_token"]
        self.refresh_token = tokens.get("refresh_token", self.refresh_token)
        self.access_token_expires = time.time() + int(tokens.get("expires_in", 0)) - 60
        if self.on_tokens_updated:
            self.on_tokens_updated(self.refresh_token, self.access_token, self.access_token_expires)

    def _request(self, method, path, **kwargs):
        if not self.access_token or time.time() >= self.access_token_expires:
            self._refresh()
        for attempt in range(2):
            resp = self.session.request(method, self.base_url + path,
                                        headers={"Authorization": f"Bearer {self.access_token}"},
                                        timeout=REQUEST_TIMEOUT, **kwargs)
            if resp.status_code == 401 and attempt == 0:
                self._refresh()  # token revoked/expired early; retry once
                continue
            break
        if resp.status_code == 408:
            raise FleetError("Vehicle is offline or asleep")
        if not resp.ok:
            raise FleetError(f"{method} {path} failed [{resp.status_code}]: {resp.text}")
        return resp.json()["response"]

    def vehicles(self):
        return self._request("GET", "/api/1/vehicles")

    def vehicle(self, vehicle_tag):
        """Vehicle summary (includes 'state'); does not wake the car."""
        return self._request("GET", f"/api/1/vehicles/{vehicle_tag}")

    def find_vehicle(self, display_name):
        for v in self.vehicles():
            if v.get("display_name") == display_name:
                return v
        return None

    def wake_up(self, vehicle_tag, timeout=60, interval=3):
        """Wake the vehicle and block until it reports 'online'. Skips the (billed) wake if already online."""
        if self.vehicle(vehicle_tag).get("state") == "online":
            return True
        self._request("POST", f"/api/1/vehicles/{vehicle_tag}/wake_up")
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(interval)
            if self.vehicle(vehicle_tag).get("state") == "online":
                return True
        logging.error(f"Vehicle {vehicle_tag} did not come online within {timeout}s")
        return False

    def vehicle_data(self, vehicle_tag, endpoints=VEHICLE_DATA_ENDPOINTS):
        return self._request("GET", f"/api/1/vehicles/{vehicle_tag}/vehicle_data",
                             params={"endpoints": endpoints})
