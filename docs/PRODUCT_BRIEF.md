# Product brief: دل‌قرص (Del-Ghors)

## Problem
Elderly people with several medicines forget a dose or take it twice. Family
members who live elsewhere worry and keep phoning.

## Users
- Elder: daily user. May have weak eyesight or little experience with phones.
  Needs very few buttons and almost no typing. Has their own phone.
- Companion (child, spouse, nurse): usually sets everything up and wants to know
  when something needs attention. An elder may have more than one.

## What makes it different
Persian reminder apps already exist (with photos, sounds, caregiver messages).
Our edge must be simplicity, reliability and a pill box on screen that matches
the real box at home.

## Core features
- Companion account with username and password; no e-mail or SMS. A forgotten
  password can only be reset by the server operator with a server-side command
  (no self-service reset).
- Companion creates a care profile and enters medicines, schedules, box layout
  and appointments while the profile is a setup draft.
- Elder signs in on their own phone with a short-lived, single-use 6-digit code
  opened through a profile-specific link or QR code. No password for the elder.
- The elder's device session lasts 365 days and slides forward with every use;
  a lost refresh response after an internet drop does not end the session.
- First elder sign-in shows a consent screen for the creating companion. The
  elder can accept or reject it, and can revoke or re-grant access later.
- In phase 1 the elder only views medicines, schedules, pill box, appointments
  and settings. The elder's actions are: present, "Later", confirm, undo a
  confirmation within 2 minutes, "I arranged the box", and revoking or
  re-granting companion access. There is no logout button on the elder home
  screen; logout is in a secondary settings screen. If no active companion
  remains, logout shows a warning and needs a second confirmation because no
  one can create a new sign-in code.
- One pill box per profile: 2, 4 or 6 compartments. Each compartment holds one
  medicine and each medicine is in at most one compartment. No stock counting.
- Medicines, schedule times, dose amounts and doctor appointments.
- Duplicate reminders are prevented: two schedules of one medicine may not
  overlap on the same weekday and time with intersecting dates; if a schedule
  or time-zone change would add another reminder today for a medicine already
  confirmed today, the companion sees a warning and must confirm explicitly
  before saving. The elder's card then shows factually at what time(s) that
  medicine was confirmed today. No medical advice is given.
- The elder today screen works across midnight: a dose from just before
  midnight that is still inside its window stays visible, and a confirmation
  stays visible while its 2-minute undo is still open.
- The elder screen refreshes periodically while visible and when returning to
  the page, uses server time for countdowns, reports a reminder as shown only
  while the page is visible, and on a connection failure shows «ثبت نشد» with
  a retry without ever showing success before the server confirms.
- Read aloud: recorded Persian audio clips, played by a large «شنیدن» button.
- Companion is informed about appointments and unconfirmed doses (phase 2).

## Pill box rules
- Each compartment belongs to one medicine, not to a meal or a dose time.
- Medicines beyond the box capacity are kept "outside the box". They still get
  reminders and can be confirmed, but no compartment is highlighted.
- After the profile is active, any layout change (adding to, moving between,
  removing from compartments, swapping, or changing box size) shows a warning
  on the elder's screen: rearrange the real box. The warning stays until the
  elder or an active manager companion taps "I arranged the box".
- The app does not track how many pills are in a compartment. Refill tracking
  and refill warnings are phase 3.

## One dose, start to end
1. At the scheduled time the elder's screen shows the due medicine and
   highlights its compartment, if it has one. The elder can tap the big
   "Listen" button to hear which compartment is due.
2. The elder can tap "Confirm" or "Later" (once, 15 minutes by default).
   Window and snooze length are profile settings; defaults are 60 and 15
   minutes.
3. "Confirm" inside the window records "confirmed". A dose cannot be confirmed
   before its scheduled time. After the window, confirming is still possible
   until the end of the day on which the window ends (profile time zone) and is
   recorded as "confirmed late". After the window the elder is never told
   "take it now".
4. A confirmation can be undone within 2 minutes («برگرداندن تأیید»). The dose
   returns to its exact previous state (scheduled, unconfirmed, or unknown,
   with the overdue rule reapplied if the deadline passed) and the undo is
   written to the audit log.
5. If the reminder was actually shown on the elder's device and the window ends
   with no response, the dose becomes "unconfirmed". If the server has no
   evidence that the reminder was shown, the dose becomes "unknown", not
   "unconfirmed because the elder ignored it". This distinction is mandatory.
6. If nobody opens the app for a while — even longer than the 7-day horizon —
   the server remembers the last generation point and later fills every missed
   dose directly as "unknown". Changing a schedule, medicine or time zone
   never creates made-up past doses: the old state is caught up first and the
   new rules start only from now. A new schedule or edit that would add a
   same-day reminder for an already-confirmed medicine requires the
   companion's explicit confirmation after a factual warning.
7. The today screen works across midnight: an earlier-day dose still inside
   its window, and a confirmation still inside its 2-minute undo window, remain
   visible and actionable after 00:00.
8. Phase 2: companions are notified about unconfirmed doses. Unknown is not
   presented as ignored. The web app is not a reliable alarm: it can only show
   and play a reminder while the elder's page is open. Reliable local alarms
   come with the mobile app in phase 4.

## Login, setup and consent
- A companion signs up with username and password, creates a care profile and
  enters data as a setup draft. The profile is not active yet.
- A setup draft expires and is deleted after 7 days without the elder's first
  sign-in. If the elder rejects consent at first sign-in, the draft is deleted
  immediately.
- The creating companion generates a 6-digit, single-use, 5-minute code for the
  elder. The code only works together with the profile-specific link or QR
  code; six digits alone never identify an account.
- On first sign-in the elder accepts or rejects consent for the creating
  companion. Only after acceptance does the profile become active and do dose
  events start.
- After activation, the elder can revoke the companion's access at any time.
  The elder keeps all data. If no active manager companion remains, the elder
  sees the warning «کسی داروها را مدیریت نمی‌کند» and can re-grant access to
  that companion. Logging out in that state shows a warning and requires a
  second confirmation, because re-entry needs a companion-generated code.
- Adding any new companion in phase 2 requires the elder's approval. A
  companion can never add another companion.
- While consent is active, the creating companion can generate a new sign-in
  code for a new device. Redeeming it replaces the elder's previous device
  session and is written to the audit log.
- Honest security limits: a 6-digit code carried by the companion cannot prove
  who is holding the elder's phone; consent is ultimately based on family trust
  and device possession. There are no printed recovery codes and no passkeys in
  phase 1. If the elder has revoked every companion and then loses the trusted
  device, there is no self-service way back in.
- A companion who forgets their password cannot reset it themselves. With no
  e-mail or SMS, the server operator resets it with a documented server-side
  command after checking who they are out of band; that reset signs the
  companion out everywhere. The elder session is deliberately not rotated on
  refresh so a dropped connection cannot log the elder out; the accepted cost
  is that a stolen elder cookie stays valid until logout, replacement on a new
  device, or 365 days without use.
- There is no data deletion after activation in phase 1: no API, CLI or screen
  deletes an active profile, medicines, schedules, dose history, appointments
  or audit rows. Revoking the companion, logging out or losing access keeps
  the data. Only a setup draft is deleted on expiry or rejection. Export and
  deletion of active-profile data are phase 3 work (`P3-04`).
- If no active manager companion remains and the elder logs out, they cannot
  sign in again in phase 1 because only an active manager can generate a
  sign-in code. The logout warning and second confirmation exist for this
  reason.

## Audio and browser limits
- The project owner records fixed Persian clips. Clips name the compartment
  number, never a medicine name, and never say "take it now" after the window.
- Browsers may block autoplay. The elder screen always has a large "Listen"
  button that plays or replays the current reminder after a tap.
- Audio files are bundled with the app. No external TTS, CDN or online service.

## Phases
1. Web foundation: companion account (with operator password reset), setup
   draft, elder code sign-in, long-lived sliding elder session, consent and
   revocation, re-grant, medicines, schedules with duplicate-slot prevention
   and same-day duplicate warning, one pill box, today's doses with midnight
   carry-over, confirm / undo confirm within 2 minutes / later / late confirm,
   catch-up of missed doses as unknown, appointments, read aloud, layout
   warning, no-manager warning and guarded logout, elder read-only views,
   visible-only periodic refresh with server time and offline «ثبت نشد» retry.
   No data deletion after activation. One companion only: the creator.
2. Companions: inviting additional companions with elder approval, viewer and
   manager roles, companion dashboard, in-app notifications, Celery jobs for
   unconfirmed doses and appointment notices.
3. Reports (PDF), refill tracking and warnings, emergency card, deployment,
   profile data export and deletion after activation.
4. Mobile app (Capacitor) with reliable local alarms and offline sync.

## Not now
SMS, e-mail, speech to text, TTS, drug interaction checks, prescription
scanning, 3D engine, smart hardware, pill inventory, printed recovery codes,
passkeys, self-service password reset, more than one pill box per profile.

## Still open for later phases
- Who refills the real box, how often, and how the app should warn (phase 3).
- Appointment reminder timing and wording (phase 2).
- Exact companion dashboard contents (phase 2).
- Data export/deletion after activation: retention, legal and audit rules
  (phase 3, P3-04).
