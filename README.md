# teslaTweets
Python script that checks the status of your Tesla and tweets out on your behalf.


## Description
This is a simple Python script that combines the use of your Tesla's connection and X (Twitter) in order to let your Tesla tweet out its status and changes.

The script will check your Tesla's Odometer, Charging state, and Maintenance schedule.

It uses the following APIs:
- [Tesla Fleet API](https://developer.tesla.com/docs/fleet-api) (via a small built-in client, `teslatweets/fleet.py`)
- [X API v2](https://docs.x.com/x-api) via the official [X Python SDK (xdk)](https://pypi.org/project/xdk/)
- [OpenStreetMap Nominatim](https://nominatim.org) via [geopy](https://pypi.org/project/geopy/) for road trip tweets (no API key needed)


## Tesla Fleet API setup (one time)
Tesla no longer supports third-party apps on the legacy Owner API, so you need your own Fleet API app.
Note that the Fleet API is billed per request; the script wakes the car and fetches its data once per run.

1. Create an app at [developer.tesla.com](https://developer.tesla.com), then under **Credentials & APIs**:
    - **OAuth Grant Type**: *Authorization Code and Machine-to-Machine*. `client-credentials` alone is only
      enough for step 3; reading your car needs the authorization code login.
    - **Allowed Origin(s)**: `https://<your-domain>` (the domain that hosts your public key in step 2)
    - **Allowed Redirect URI(s)**: any URL you control, e.g. `https://<your-domain>/callback` (the page doesn't need to load)
    - **API and Scopes** > Manage > Fleet API: *Vehicle Information* and *Vehicle Location*
    - Note the **Client ID** (saved as `TESLA_CLIENT_ID`) and **Client Secret** (entered once during setup, not saved)
2. Host your public key at `https://<your-domain>/.well-known/appspecific/com.tesla.3p.public-key.pem`
    ```
    openssl ecparam -name prime256v1 -genkey -noout -out private-key.pem
    openssl ec -in private-key.pem -pubout -out com.tesla.3p.public-key.pem
    ```
3. Register your app in your region (`na`, `eu`, or `cn` base URL; see `teslatweets/fleet.py`):
    ```
    # Partner token
    curl -X POST https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token \
      -d grant_type=client_credentials -d client_id=$CLIENT_ID -d client_secret=$CLIENT_SECRET \
      -d scope="openid vehicle_device_data vehicle_location" \
      -d audience=https://fleet-api.prd.na.vn.cloud.tesla.com
    # Register the domain hosting your public key
    curl -X POST https://fleet-api.prd.na.vn.cloud.tesla.com/api/1/partner_accounts \
      -H "Authorization: Bearer $PARTNER_TOKEN" -H "Content-Type: application/json" \
      -d '{"domain": "<your-domain>"}'
    ```
4. The first run of `teslatweets` will open a Tesla login link, then ask you to paste the redirected URL. Tokens are saved to `~/.teslatweet-data` and refreshed automatically.

**Upgrading from 2.x:** the old Tesla refresh token from the Owner API won't work with the Fleet API. On first run, the script detects this and walks you through the Tesla part of setup again. Your X settings are kept, and the no-longer-used `GOOGLE_API_KEY` is removed from the file automatically.


## Installation
Requires Python 3.11 or newer (the default on Raspberry Pi OS Bookworm).

0. Clone the repository
1. From the root folder of the cloned repository, use pip to install
    'pip3 install . --break-system-packages --user'
    Needs to add the --break-system-packages in order to run outside of virtualenvs 
2. Reboot the system
3. Run the script
    'teslatweets'
4. Your first run will guide you through the User Data set up
5. After User Data set up, try a run manually by just running the script again
    'teslatweets'
6. This will create a log file and record current mileage for the milestones (every 1000 miles) and maintenance checks
7. Create a cronjob so it can run at an interval daily
    hint: https://crontab.guru/

## Credits
Thanks to the original libraries this project was built on:
- teslaJSON - [gglockner](https://github.com/gglockner/teslajson/commits?author=gglockner)
- Twython - [michaelhelmick](https://github.com/ryanmcgrath/twython/commits?author=michaelhelmick)
- TeslaPy - [tdorssers](https://github.com/tdorssers/TeslaPy)

Location data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Disclaimer
This software is provided as-is.  This software is not supported by or endorsed by Tesla Motors nor by X Corp. The author makes no guarantee to release an updated version to fix any incompatibilities.
