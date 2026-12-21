#!/usr/bin/env python3
"""Create an MTN MoMo *sandbox* API user + API key for AgriBridge Collections.

Usage (the subscription key is read from the environment, never typed on the command line):
    export MTN_MOMO_SUBSCRIPTION_KEY='<Primary key of your Collections subscription>'
    python3 scripts/mtn_sandbox_provision.py

It prints the two values to put in Render as MTN_MOMO_API_USER and MTN_MOMO_API_KEY.
Sandbox only. Production credentials come from MTN after go-live approval.
"""
import os
import sys
import uuid

import requests

BASE = "https://sandbox.momodeveloper.mtn.com"
CALLBACK_HOST = "agribridge-1-og7a.onrender.com"


def main():
    key = os.environ.get("MTN_MOMO_SUBSCRIPTION_KEY", "").strip()
    if not key:
        sys.exit("Set MTN_MOMO_SUBSCRIPTION_KEY first (Primary key from the MTN portal Profile > Subscriptions).")
    api_user = str(uuid.uuid4())
    hdr = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/json"}

    r = requests.post(f"{BASE}/v1_0/apiuser", headers={**hdr, "X-Reference-Id": api_user},
                      json={"providerCallbackHost": CALLBACK_HOST}, timeout=30)
    if r.status_code != 201:
        sys.exit(f"Create API user failed ({r.status_code}): {r.text[:300]}")

    r = requests.post(f"{BASE}/v1_0/apiuser/{api_user}/apikey", headers=hdr, timeout=30)
    if r.status_code != 201:
        sys.exit(f"Create API key failed ({r.status_code}): {r.text[:300]}")
    api_key = r.json().get("apiKey")

    print("\nAdd these to Render (service agribridge-1 > Environment):")
    print(f"  MTN_MOMO_API_USER = {api_user}")
    print(f"  MTN_MOMO_API_KEY  = {api_key}")
    print("  MTN_MOMO_ENV      = sandbox")
    print("  MTN_MOMO_SUBSCRIPTION_KEY = (the Primary key you exported)")


if __name__ == "__main__":
    main()
