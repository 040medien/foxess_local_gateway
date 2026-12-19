# Docker proxy (no extra Wi-Fi AP)

```
M1 inverter ──TLS :14431──> UDM Pro (DNAT) ──> Docker: foxess-proxy ──MQTT──> Home Assistant
                                                     └── optional relay ──> FoxESS Cloud
```

The inverter stays on the normal LAN. The M1 connects to a FoxESS cloud IP
(e.g. `8.209.116.72:14431`) through the default gateway, so the router
redirects that connection to the container. This doesn't rely on DNS: the M1
appears to use built-in IPs, so a DNS rewrite alone probably won't work.

## 0. Find the inverter and confirm its IP

Do this in daylight: the inverter is off without solar power. All addresses in
this guide are made-up examples (see the table in section 2); `192.168.10.50`
stands for the inverter.

**a) Find a candidate.** In UniFi → Client Devices, look for a client named
`espressif` (the maker of the inverter's Wi-Fi chip). Or from a computer on the
same LAN:

```bash
ping -c 3 192.168.10.50
arp -a | grep -i espressif      # shows IP and MAC address
```

The name alone proves nothing: many smart plugs and sensors use the same chip.
A port scan doesn't help much either. The M1 has **no open TCP ports**, because
it only makes outgoing connections.

**b) Confirm it's a FoxESS M1.** Listen for its broadcasts for about two minutes
on a computer in the same LAN, using the MAC address from step a:

```bash
sudo tcpdump -i en0 -n -e ether host aa:bb:cc:dd:ee:ff
```

`en0` is the usual interface on a Mac; on Linux, find yours with `ip link`.
Stop with Ctrl+C.

| You see | Meaning |
| --- | --- |
| UDP to `192.168.10.255.3334` about every 12 seconds | ✅ M1 heartbeat |
| UDP to `255.255.255.255.6364` in short bursts, about once a minute | ✅ M1 mesh discovery |
| Neither after two minutes | ❌ Probably another device, or your computer is on a different network/VLAN |

**c) Confirm it talks to the FoxESS cloud through the UDM.** Via SSH on the UDM,
before you create any rules:

```bash
conntrack -L -s 192.168.10.50 2>/dev/null
```

| You see | Meaning |
| --- | --- |
| `ESTABLISHED ... dst=8.209.116.72 ... dport=14431` | ✅ The cloud connection. It passes through the UDM, so the rules below can redirect it. The cloud IP may differ. |
| `SYN_SENT ... dst=192.168.1.1 ... dport=6666 [UNREPLIED]` | Normal: the M1 looks for a local controller at a built-in address |
| No line with `dport=14431` | ❌ Wrong device, inverter offline, or its traffic doesn't pass through the UDM. Don't continue until this is clear. |

## 1. Start the container

Create a `.env` next to `docker-compose.yaml`:

```env
MQTT_HOST=192.168.10.30
MQTT_USERNAME=foxess
MQTT_PASSWORD=change-me
RELAY_ENABLED=false     # true = also forward to FoxESS Cloud (FoxESS app keeps working)
```

```bash
docker compose up -d --build
docker compose logs -f
```

If `MQTT_HOST` is missing, the container still starts but only logs the
telemetry. Look for `MQTT_HOST is not set` in the log if nothing shows up in Home
Assistant.

### Optional: use your own `config.json`

Only needed for options the environment variables don't cover. If
`/data/config.json` exists, it is used as it is and `MQTT_*`, `RELAY_*` and
`INVERTER_CONTROL` are **ignored**, so `.env` isn't needed.

```bash
mkdir -p data                                     # ignored by git
cp docker/config.example.json data/config.json    # then edit it: MQTT login etc.
docker compose up -d
docker compose cp data/config.json foxess-proxy:/data/config.json
docker compose restart
rm data/config.json                               # contains your MQTT password
```

If you mount a host folder at `/data`, put the file there as `config.json`
instead. The folder must be writable for user ID 1000 (`sudo chown 1000 FOLDER`)
and the file readable for it.

Start from `docker/config.example.json`, not from `local-cloud.example.json`,
which is meant for the Raspberry Pi:

- **Paths** must be below `/data`, the only place the container user can write to.
- **`relay.upstreams`** must have exactly one entry. The router's NAT hides the
  original cloud address, so the proxy can't choose between several and the
  relay would not connect.

## 2. UDM Pro setup (step by step)

Written for **UniFi Network 11.x** (zone-based firewall, current as of
December 2026). Ubiquiti moves menus between releases. If a menu name differs
on your UDM, look for the **field names** shown below; they change much less.

### Addresses used in this guide

All addresses are **made-up examples**. Replace them with your own everywhere:

| Example | What it is | Where to find yours |
| --- | --- | --- |
| `192.168.10.50` | Inverter | The IP you confirmed in section 0 |
| `aa:bb:cc:dd:ee:ff` | Inverter's MAC address | `arp -a` or UniFi → Client Devices |
| `192.168.10.20` | Docker host | `ipconfig getifaddr en0` on macOS, `hostname -I` on Linux |
| `192.168.10.30` | MQTT broker | Home Assistant → Settings → Devices & Services → MQTT |
| `192.168.10.1` | UDM Pro (LAN address) | Your default gateway |

Don't replace `8.209.116.72` (FoxESS cloud) or `192.168.1.1:6666` (built into
the inverter): those are real addresses.

Do the steps **in order** and do the check after each one: every check tells you
whether that step worked.

---

### Step 0: Container running

Start the container first (section 1). Check from any other computer on the LAN:

```bash
nc -vz 192.168.10.20 14431
```

✅ `succeeded` / `open`. ❌ If it fails, stop here: start the container and
check the host's firewall. The UDM steps can't work until this passes.

---

### Step 1: Give the inverter a fixed IP

All rules below match on the inverter's IP. If it ever changes, every rule
silently stops working.

1. UniFi → **Client Devices** → click `espressif` (`aa:bb:cc:dd:ee:ff`).
2. Open its **Settings** (gear icon).
3. Turn on **Fixed IP Address** and set it to `192.168.10.50`.
4. Optional: rename the client to `FoxESS M1` so you can find it later.
5. **Apply**.

✅ The client's details show `Fixed IP 192.168.10.50`.

Also give the **Docker host** a fixed IP the same way.

---

### Step 2: Destination NAT (send the inverter's cloud traffic to Docker)

UniFi **Network → Policy Engine → Policy Table** → create a new entry of type
**NAT**. The NAT rules and the firewall rule (step 4) are all in this table.

Fill in the form **from top to bottom**. The port fields stay greyed out until
Protocol is set to TCP.

| Field | Value |
| --- | --- |
| Name | `FoxESS to proxy (DNAT)` |
| Type | **Dest. NAT** |
| Interface/VPN Tunnel | your LAN, e.g. `Default (1) 192.168.10.0/24`. **Not** WAN. |
| IP Version | **IPv4** |
| Protocol | **TCP**. Not `All`: see the warning below. |
| Translated IP Address | `192.168.10.20` |
| Translated Port | tick the box → `14431` (if it stays greyed out, leave it off: the port is then kept as it is) |
| Source | **IP** → **Specific** → `192.168.10.50` |
| Source → Match Opposite | off |
| Source → Port | **Any** |
| Destination | **Any**. Don't enter `8.209.116.72`: the inverter knows several cloud IPs. |
| Destination → Port | **Specific** → `14431` |
| Syslog Logging | off (turn it on temporarily if you're troubleshooting) |
| Exclude | **off** (on would mean "don't translate this traffic") |

**Save.**

> ⚠️ **Protocol `All` with Port `Any` also works, but redirects too much.** The
> rule then sends *everything* the inverter routes through the UDM to the Docker
> host, not just the cloud connection. For example, its constant retries to
> `192.168.1.1:6666` would reach whatever listens on port 6666 there. It also
> hides those attempts from the firewall rule in step 4, so you can't tell
> whether that rule works.

✅ The entry shows in the Policy Table, not paused. Open it again and check that
Protocol is `TCP` and the destination port is `14431`.

---

### Step 3: Masquerade (so replies come back through the UDM)

Why: the inverter and Docker host are on the same network. Without this rule
the Docker host answers the inverter directly, the inverter sees a reply from
the "wrong" IP and drops it, and **nothing works, with no error anywhere**.
This is the step that's easiest to forget.

Same place (**Policy Table**) → create another **NAT** entry:

| Field | Value |
| --- | --- |
| Name | `FoxESS to proxy (masquerade)` |
| Type | **Masquerade** |
| Interface/VPN Tunnel | the **same LAN** as in step 2. **Not** WAN. |
| Translated Port | off |
| IP Version | **IPv4** |
| Protocol | **TCP** |
| Source | **IP** → **Specific** → `192.168.10.50` |
| Source → Port | **Any** |
| Destination | **IP** → **Specific** → `192.168.10.20` |
| Destination → Port | **Specific** → `14431` (`Any` works too) |
| Match Opposite (both), Syslog Logging, Exclude | off |

**Save.**

---

### Step 4: Block the inverter from the internet

UniFi **Network → Policy Engine → Policy Table** → create a new entry of type
**Firewall**.

| Field | Value |
| --- | --- |
| Name | `Block FoxESS internet` |
| Source Zone | **Internal** |
| Source | **Device** → `FoxESS M1` (or **IP** → `192.168.10.50`) |
| Action | **Block** |
| Destination Zone | **External** |
| Destination | **Any** |
| Protocol | **All** |
| IP Version | **Both** (IPv4 and IPv6) |
| Connection State | **All** |
| Schedule | **Always** |

**Save.** If the policy list is ordered, this policy needs no special position
because nothing else allows the inverter out. If you have an "allow
all IoT to internet" style policy, put this one **above** it.

Why this doesn't break the proxy: the redirect in step 2 happens **before**
the firewall decides, so to the firewall the inverter's traffic is going to
`192.168.10.20` (Internal), not to the internet. Only real internet attempts are
blocked, for example to `192.168.1.1:6666` or firmware/time servers.

---

### Step 5: Make the inverter reconnect

The inverter keeps its old cloud connection open for hours. Kill it once.
SSH into the UDM (`ssh root@192.168.10.1`), then:

```bash
conntrack -D -s 192.168.10.50
```

Within about a minute, the container log (`docker compose logs -f`) should
show:

```
{"event":"connect", ...}
{"event":"registration","serial":"<your serial>", ...}
{"event":"telemetry", ...}
```

With `RELAY_ENABLED=true` you'll also see `relay_connected`.

---

### Step 6: Final check (on the UDM)

```bash
conntrack -L -s 192.168.10.50 2>/dev/null | grep -v 3334
```

| You see | Meaning |
| --- | --- |
| `dst=8.209.116.72 dport=14431 ... src=192.168.10.20 sport=14431` and `ESTABLISHED` | ✅ Working: the inverter thinks it's talking to FoxESS, but the reply comes from your proxy. |
| `dst=8.209.116.72 ... src=8.209.116.72 ... ESTABLISHED` | ❌ Still going to the real cloud: the old connection is alive (repeat step 5) or step 2 doesn't match (check Source IP, port, interface = LAN). |
| `... src=192.168.10.20 ... SYN_SENT` / `UNREPLIED` | ❌ Step 3 missing or wrong (masquerade), or nothing is listening on `192.168.10.20:14431` (repeat step 0). |
| only `192.168.1.1 dport=6666 ... UNREPLIED` lines | Normal background noise. The inverter is between connections; wait 1–2 minutes and check again. |

In Home Assistant, **Settings → Devices & Services → MQTT → Devices** shows
**two** devices:

- `FoxESS Local Gateway`: the proxy itself, with a single `Connected` entity.
  It appears as soon as the proxy reaches MQTT.
- **The inverter, named after its serial number** (model `M1-800-E`): power,
  voltage, energy, power limit and so on. It appears after the first telemetry,
  which can take a few minutes after the inverter connects.

---

### Undo everything

In the **Policy Table**, open each of the three entries from steps 2–4 and
click **Pause**, then run
`conntrack -D -s 192.168.10.50` on the UDM. The inverter goes straight back to
the FoxESS cloud.

### Notes

- **At night the inverter is off** (no solar power). No connection after dark
  is normal; test during daylight.
- The UDM only sees this traffic because the inverter sends it via the
  gateway (verified with `conntrack`). Wi-Fi access points need no changes.
- Keep the UDM rules even with `RELAY_ENABLED=true`: the relay comes from the
  Docker host, which has its own internet access.
