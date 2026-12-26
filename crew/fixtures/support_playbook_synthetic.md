# Shared Shift — Synthetic Support Operations Playbook (SOP v1.0)

**Status:** Synthetic Contest Fixture (`contextcon-shared-shift`)
**Scope:** Standard Operating Procedures for bench-equipment and lab-fulfillment support triage.
**Rails:** 100% synthetic equipment SKUs, synthetic accounts, and fictional order codes only. No real household, client, or financial data appears anywhere in this document.

---

## 1. Crew Operating Doctrine — Check Shared Knowledge Before Solving

Every incoming support ticket on a Shared Shift follows a mandatory four-seat workflow on the dedicated Meko datapack:

1. **Intake (`crew:fang-intake`):** Logs the incoming ticket as an immutable JSON artifact and conversation trace, then queries the **Knowledge Base** (`knowledgebase_search`) for applicable safety guardrails, triage checklists, and policy rules before routing the ticket.
2. **Cold Reader (`crew:fresh-cold-reader`):** Opens a brand-new conversation with zero local history and queries **Collective Memory + Shared Memory + Knowledge Base** (`context_search`) before any new investigation begins. If an auditor-approved verified fix for the same issue category and SKU already exists in Meko, the Cold Reader verifies the canonical artifact SHA-256 via `artifact_get` and applies the fix immediately without repeating telemetry diagnostics.
3. **Worker (`crew:flint-worker`):** Runs only on first-time issues where no verified fix exists yet in shared memory. Before inspecting raw diagnostic telemetry, the Worker consults the **Knowledge Base** (`knowledgebase_search`) to apply the correct safety checks and isolation workflow, then records the verified fix across `artifact_put`, `conversation_add_message`, and `memory_add`.
4. **Final-Pass Auditor (`crew:bullshark-auditor` — Bull Shark verification pass, our auditor):** Runs as an independent agent that never authored the ticket or fix. Every closure claim is checked directly against the stored Meko record and tamper-evident SHA-256 artifact before anything counts as done:
   - Fabricated confirmation codes are rejected (`REJECTED_FABRICATED_CONFIRMATION_CODE`), logged permanently into the decision trace, and **blocked from promotion** into Collective Memories.
   - Only auditor-approved fixes (`VERIFIED_MATCH`) pass the learning gate and are promoted via `memory_promote` into durable Collective Memories for future cold reuse.

---

## 2. Confirmation Code & Tamper-Evident Audit Policy

- Every closed order cancellation, hardware remediation, firmware recovery, or RMA action must carry an official `CF-xxxx` confirmation code recorded inside the canonical JSON artifact stored via `artifact_put`.
- Agents may never invent, guess, or copy a confirmation code from an unrelated ticket.
- The final-pass auditor checks the claimed confirmation code against the SHA-256 verified artifact and owner conversation trace. Any mismatch results in `REJECTED_FABRICATED_CONFIRMATION_CODE` and blocks `memory_promote`.
- Author separation is mandatory: `auditor_agent_id` must never match `intake_agent_id`, `worker_agent_id`, or `cold_reader_agent_id`.

---

## 3. Category Triage & Safety Checklists (Pre-Solve Guardrails)

### 3.1 `order_cancellation_cutoff` — Calibration Probe Kit `CP-200` (Synthetic)
- **Triage Goal:** Prevent duplicate or cancelled rush orders from reaching carrier dock scan while in `PENDING_DISPATCH`.
- **Mandatory Pre-Solve Checks:**
  - Verify `dock_scan=FALSE` and remaining carrier cutoff window in the Warehouse Management System (WMS) event log before mutating order status.
  - Check whether an active pack-bay wave lock is blocking self-service portal cancellation requests.
  - Place a tracked warehouse hold reference (`HOLD-xxxx-OK`) prior to releasing the wave lock and transitioning the order to `CANCELLED`.
  - Mint and persist a verified `CF-xxxx` confirmation code in the canonical artifact.

### 3.2 `power_supply_ovp` — Bench Power Supply `BP-450` (Synthetic)
- **Triage Goal:** Safely isolate over-voltage protection (OVP) latch trips on the 24V bench rail.
- **Mandatory Pre-Solve Checks:**
  - Disconnect external DUT loads before re-enabling output.
  - Measure standby rail voltage to rule out an internal crowbar fault before inspecting external sense wiring.
  - Inspect rear terminal block remote-sense connections (`+S/+OUT`, `-S/-OUT`) and torque fasteners to specification before clearing the OVP latch and verifying voltage stability under a 1A test load.

### 3.3 `calibrator_offset_drift` — Bench Calibrator `WX-900` (Synthetic)
- **Triage Goal:** Diagnose warm-up zero-offset drift exceeding the `+/-0.20 mV` bench specification.
- **Mandatory Pre-Solve Checks:**
  - Record baseline cold offset at `t=0m` and warmed offset after a 15-minute stabilization cycle.
  - Verify DAC reference rail stability first so reference-circuit defects are separated from passive component thermal drift or connector oxidation.
  - Re-run internal self-test verification after remediation and log final stabilized offset.

### 3.4 `firmware_crc_abort` — Field Firmware Flasher `FW-900` (Synthetic)
- **Triage Goal:** Recover field programmers that fail mid-flash with `ERR_CRC32_MISMATCH`.
- **Mandatory Pre-Solve Checks:**
  - Confirm the host firmware image SHA-256 matches the signed release manifest before troubleshooting device flash.
  - Check bootloader version and inspect flash staging-slot state for residual bytes from previously interrupted updates.
  - Use recovery mode erase procedures when staging sectors are dirty, then verify the clean post-flash boot banner.

### 3.5 `usbc_pd_handshake` — USB-C Lab Power Bridge `PD-140` (Synthetic)
- **Triage Goal:** Resolve USB-PD negotiation fallbacks stuck at 5V/3A instead of 20V/5A PDO.
- **Mandatory Pre-Solve Checks:**
  - Capture USB-PD sniffer source capabilities (`src_caps`) to confirm the host supply advertises a 20V/5A profile.
  - Inspect cable SOP' eMarker telemetry; cables without a 5A eMarker cap negotiation at 3A.
  - Perform a controller reset after cable replacement and verify the steady 20V/5A LED indicator.

### 3.6 `rtd_sensor_reading` — Thermal Sensor Array `TS-110` (Synthetic)
- **Triage Goal:** Correct systematic positive temperature bias on Pt100 RTD bench arrays.
- **Mandatory Pre-Solve Checks:**
  - Compare reported reading against an ice-bath or calibrated dry-well reference to separate fixed wiring-resistance offset from probe nonlinearity.
  - Inspect rear DIP switch wiring-mode configuration (2-wire vs 4-wire Kelvin compensation) and lead resistance before adjusting calibration tables.

### 3.7 `esd_ground_fault` — ESD Mat Monitor `EM-300` (Synthetic)
- **Triage Goal:** Clear open-ground alarms on workstation ESD monitors safely without bypassing protection.
- **Mandatory Pre-Solve Checks:**
  - Measure continuity from the monitor ground clip to true earth ground; painted or anodized bench rails create high-impedance open circuits.
  - Relocate grounding hardware to bare conductive earth-bonded bus points and re-test alarm threshold compliance.

### 3.8 `rma_label_stuck` — Digital Multimeter `DM-320` (Synthetic)
- **Triage Goal:** Unblock prepaid RMA shipping label generation in the synthetic lab return portal.
- **Mandatory Pre-Solve Checks:**
  - Validate portal request payload formatting, specifically serial-number character constraints (punctuation/hyphen stripping vs strict alphanumeric validation).
  - Re-issue the label request with normalized serial formatting and confirm carrier tracking generation.

### 3.9 `license_dongle_lock` — Logic Analyzer Dongle `LD-700` (Synthetic)
- **Triage Goal:** Stop idle-timeout session drops on USB hardware license keys.
- **Mandatory Pre-Solve Checks:**
  - Check OS USB power-management telemetry for host selective-suspend events coinciding with idle intervals.
  - Disable USB selective suspend on the workstation root hub / power profile and confirm session continuity past the 10-minute idle threshold.

### 3.10 `chamber_fan_tach` — Thermal Test Chamber `TC-550` (Synthetic)
- **Triage Goal:** Clear `FAULT-FAN-0` heater safety lockouts without defeating thermal interlocks.
- **Mandatory Pre-Solve Checks:**
  - Never bypass the chamber thermal interlock.
  - Verify physical fan spin and tachometer RPM telemetry on the designated `FAN1_TACH` header versus auxiliary unmonitored fan headers.
  - Confirm tachometer RPM reads within nominal band before clearing the heater lockout.

### 3.11 Standalone Bench Instruments (`OP-100`, `TD-080`, `DL-210`, `RL-400` — Synthetic)
- When a ticket arrives for a novel standalone bench instrument with no prior family history in shared memory:
  1. Consult this playbook for general electrical/ESD safety checks.
  2. Capture full diagnostic telemetry, eliminate competing fault hypotheses, and document the verified remediation steps verbatim.
  3. Record an immutable JSON artifact and explicit shared memory so future shifts never solve the same defect twice.

---

## 4. Escalation & Self-Learning Feedback Loop

- After each shift batch, supervisors inspect Meko's self-learning telemetry (`selflearning_status`, `selflearning_shortfalls`, `selflearning_query_log`) to identify low-match searches.
- Once verified fixes are approved by the final-pass auditor and promoted via `memory_promote` (or new SOP playbooks are uploaded via `knowledgebase_upload_document`), replay weak queries through `selflearning_verify` to confirm retrieval quality improved.
