# Product brief: دل‌قرص (Del-Ghors)

## Problem
Elderly people with several medicines forget a dose or take it twice. Family
members who live elsewhere worry and keep phoning.

## Users
- Elder: daily user. May have weak eyesight or little experience with phones.
  Needs very few buttons and almost no typing.
- Companion (child, spouse, nurse): usually sets everything up and wants to know
  when something needs attention. An elder may have more than one.

## What makes it different
Persian reminder apps already exist (with photos, sounds, caregiver messages).
Our edge must be simplicity, reliability and a pill box on screen that matches
the real box at home.

## Core features
- Sign up and personal profile; invite one or more companions.
- Medicines, dose times and doctor appointments.
- Pill box with 2, 4 or 6 compartments, friendly blue design with some depth.
- Read aloud: which compartment now (recorded Persian audio clips).
- Speech to text: later.
- Companion is informed about appointments and unconfirmed doses.

## One dose, start to end
1. Dose time arrives; the elder screen highlights the compartment and reads it.
2. The elder taps "confirm" or "later".
3. No answer after the allowed time: the dose becomes "unconfirmed" and, from
   phase 2, companions are notified.
If the server has heard nothing from the elder's device, show "unknown status",
not "unconfirmed because the elder ignored it".

## Phases
1. Web: auth, profiles, medicines, pill box, today's doses, appointments,
   read aloud.
2. Companions: invitations, consent, dashboard, in-app notifications.
3. Reports (PDF), refill warnings, emergency card, deployment.
4. Mobile app (Capacitor) with local alarms. The web version is NOT a reliable
   alarm and must say so.

## Not now
SMS, e-mail, speech to text, drug interaction checks, prescription scanning,
3D engine, smart hardware.

## Open questions (ask me before writing the contract)
- Is a compartment a time of day or one medicine? Can it hold several pills?
- Who refills the real box, and how often?
- How does the elder log in on their own device (password, code from companion)?
- How long until a dose counts as unconfirmed, and how many "later" taps?
