import logging
import httpx

from functools import lru_cache  # Cache repeated domain checks.

import tldextract  # Extract the registered domain from an email domain.
from disposable_email_domains import blocklist  # Import the disposable-domain list.


# Normalize all blocked domains once when this file is imported.
DISPOSABLE_DOMAINS = {
    domain.lower().strip(".")
    for domain in blocklist
}


# Use the bundled public suffix data without downloading it at runtime.
extract_domain = tldextract.TLDExtract(suffix_list_urls=())


@lru_cache(maxsize=10000)
def is_disposable_domain(domain: str) -> bool:
    # Convert the domain to lowercase for consistent comparison.
    domain = domain.lower().strip(".")

    # Extract the registered domain, such as example.co.uk.
    extracted = extract_domain(domain)
    registered_domain = extracted.top_domain_under_public_suffix

    # Check the full domain and each parent domain against the blocklist.
    domain_parts = domain.split(".")

    for index in range(len(domain_parts)):
        candidate = ".".join(domain_parts[index:])

        if candidate in DISPOSABLE_DOMAINS:
            return True

    # Also check the registered domain when one was extracted.
    if registered_domain and registered_domain in DISPOSABLE_DOMAINS:
        return True

    return False


def validate_not_disposable_email(email: str) -> str:
    # Extract the domain part after the @ symbol.
    email_domain = email.rsplit("@", 1)[1].lower()

    # Reject the email if its domain is disposable.
    if is_disposable_domain(email_domain):
        raise ValueError("Disposable or temporary email addresses are not allowed.")

    # Return the original email when its domain is allowed.
    return email



'''
Understand the function
- httpx.get() sends the request.
- params={"email": email} sends the email as a query parameter.
- timeout=5.0 prevents waiting indefinitely.
- response.json() reads SkipSend's response.
- result.get("disposable") is True checks the exact disposable flag.
- If the API fails, we fall back to your local blocklist.
'''

def check_disposable_email_api(email: str) -> bool:
    # Define the SkipSend API endpoint.
    api_url = "https://skipsend.com/api/v1/check/"

    try:
        # Send the email address to SkipSend for checking.
        response = httpx.get(
            api_url,
            params={"email": email},
            timeout=5.0
        )

        # Raise an error if the API returns an unsuccessful HTTP status.
        response.raise_for_status()

        # Convert the API response into a Python dictionary.
        result = response.json()

        # Return True only when SkipSend confirms it is disposable.
        return result.get("disposable") is True

    except (httpx.HTTPError, ValueError) as exc:
        logging.warning("SkipSend API check failed: %s", exc)

        # Check the local blocklist when the external API is unavailable.
        email_domain = email.rsplit("@", 1)[1].lower()
        return is_disposable_domain(email_domain)


''''
Your understanding is almost correct, but **one important thing is reversed:&#x20;**`True`**&#x20;means disposable, not valid.**

Let's use your example.

Email:

`rajesh@gmail.com`

### **Step 1: Extract the domain**

```
email_domain = email.rsplit("@", 1)[1].lower()
```

Result:

`gmail.com`

### **Step 2: Split the domain**

```
domain_parts = domain.split(".")
```

Result:

```
["gmail", "com"]
```

### **Step 3: Check against the blocklist**

Yes, we have a blocklist containing approximately **10,520 known disposable email domains**.

The code checks:

- `gmail.com`
- `com`

It also checks the registered domain separately.

### **Step 4: Understand the result**

| Result  | Meaning                                         |
| ------- | ----------------------------------------------- |
| `True`  | Domain is disposable — reject it                |
| `False` | Domain is not found in the blocklist — allow it |

For example:

- `rajesh@gmail.com` → If Gmail isn't on the blocklist, returns `False` → Allowed.
- `user@known-temp-domain.com` → If listed, returns `True` → Rejected.

**Remember this:**

`True` = Block it.

`False` = Allow it.

The blocklist is not a list of valid email providers. It is a list of known temporary email providers.

'''