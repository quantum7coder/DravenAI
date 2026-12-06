# LifeDesk AI - Document Intelligence Knowledgebase

This file defines the canonical fields, document types, and their real-world keyword aliases.
You can add new synonyms or aliases under any section below without modifying Python code.
Format:
- `## Document Types` -> maps each `document_type` to indicative keywords/phrases.
- `## Fields` -> maps each canonical field name to all known label variations (case-insensitive).

---

## Document Types

### electricity_bill
- electricity
- electric bill
- electricity bill
- your electric bill
- electricibil
- power distribution
- power corporation
- power company
- electric power
- meralco
- wbsdcl
- tata power
- torrent power
- discom
- bescom
- mseb
- bses
- uppcl
- kwh
- units consumed
- total units
- meter reading
- electric meter
- meter no
- meteno
- consumer no
- electric duty
- energy charges
- generation
- transmission
- system loss
- distribution

### phone_bill
- mobile bill
- phone bill
- telecom
- broadband
- postpaid
- airtel
- jio
- vodafone
- globe
- smart
- pldt
- call charges
- data usage
- subscriber number
- mobile number
- plan charges

### receipt
- receipt
- tax invoice
- official receipt
- sales invoice
- pos transaction
- cashier
- subtotal
- grand total
- change due
- merchant
- thank you for shopping
- thank you for visiting
- thank you for your business
- store

### appointment_notice
- appointment
- appointment notice
- consultation
- clinic
- hospital
- doctor
- patient
- scheduled for
- scheduled at
- appointment date
- appointment time
- healthcare

### official_notice
- official notice
- notice to
- government of
- municipal
- tax department
- summons
- hearing
- order number
- statutory
- compliance notice
- property verification
- response deadline

---

## Fields

### due_date
- due date
- payment due date
- payment date
- pay by
- pay on or before
- payable within due date
- payment deadline
- last date
- last date of payment
- due on
- settlement date
- remit by
- dudate
- du date
- duedate

### bill_date
- bill date
- billing date
- invoice date
- statement date
- date of issue
- issue date
- issued on
- notice date
- date issued
- bildate
- billdate

### transaction_date
- transaction date
- purchase date
- receipt date
- date of purchase
- date of transaction
- txn date
- date

### appointment_date
- appointment date
- date of appointment
- scheduled date
- visit date
- consultation date

### response_deadline
- response deadline
- deadline
- respond by
- reply by
- submission deadline
- due date for response

### billing_period
- billing period
- bill period
- service period
- statement period
- for the period
- billing month
- month

### amount
- total amount due
- net payable
- please pay
- amount payable
- amount due
- total due
- grand total
- balance due
- current bill amount
- charges for this billing period
- total charges
- total amount
- net amount
- bill amount
- subtotal
- total
- nepayable
- currembilmount

### tax_amount
- tax amount
- vat
- gst
- total taxes
- government taxes
- sales tax
- tax

### account_reference_masked
- customer account number
- customer account no
- account number
- account no
- account #
- can
- consumer no
- consumer number
- consumer id
- subscriber number
- subscriber no
- customer id
- reference number
- reference no
- reference
- invoice no
- invoice number
- bill no
- bill number
- meter no
- meter number
- order no

### issuer
- meralco
- wbsdcl
- tata power
- torrent power
- airtel
- jio
- vodafone
- globe telecom
- pldt
- multan electric power company
- issued by
- billed by
- provider
- organization
- company
- merchant
- clinic
- hospital
- department

### payment_status
- payment status
- status
- unpaid
- not paid
- overdue
- past due
- paid in full
- payment received
- settled

### location
- location
- venue
- address
- room
- clinic room
- branch
- business center

### action_required
- action required
- required actions
- please note
- payment instruction
- instructions
