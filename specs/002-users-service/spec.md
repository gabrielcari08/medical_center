# Specification: API Users - Patient Management

## 1. Objective

Provide Medical Center with a single authoritative registry for the personal information of its patients. The service allows staff to register, consult, search, list, modify, deactivate, and reactivate patient records, while ensuring data quality, preventing duplicate patients, and controlling access to personal information.

The functionality solves the following problems:

- Captures the minimum personal and contact information required to identify and reach a patient.
- Prevents the creation of multiple records for the same person by making DNI unique across all patient records.
- Gives staff reliable search and listing capabilities by DNI, first name, and last name, with an optional administrative path for correcting a DNI.
- Preserves historical patient information after a patient stops being active by using deactivation instead of physical deletion, and allows administrators to reactivate patients when needed.
- Allows a patient record to be associated with a user account when the patient needs to consult their own record, without making an account mandatory for every patient.
- Provides an authorized view of the appointments associated with a patient without making patient management responsible for the appointment lifecycle.
- Restricts who can see and change patient data according to the user's role.

## 2. Use Cases & User Flow

### Actors

- **Administrator (`admin`):** staff member with full patient-management capabilities, including reactivation of inactive patients and the administrative DNI-change flow.
- **Receptionist (`receptionist`):** staff member who can register, consult, search, list, modify, deactivate, and link/unlink patients, but cannot reactivate them or execute the administrative DNI-change flow.
- **Doctor (`doctor`):** can consult and search patients, list patients including inactive ones, and view appointments, but cannot create, modify, deactivate, reactivate, change DNIs, or manage account associations.
- **Patient:** authenticated user with the `patient` role whose account is linked to a patient record. Can view only their own record and their own appointments, in read-only mode.
- **Unauthenticated visitor:** has no access to any patient operation.
- **Supporting systems:** the authentication system owns user accounts and roles; the appointments source owns appointment data.

Authorized staff for patient consultation, search, and listing (including the option to include inactive patients) are administrators, receptionists, and doctors. Patients are never authorized for search or listing.

All patient operations require an authenticated session. Unauthenticated requests are rejected as unauthenticated (401). Authenticated users whose role does not allow the requested action are rejected as forbidden (403).

### Use Cases

| ID | Use Case | Actor(s) |
|----|----------|----------|
| UC-01 | Register a patient | Administrator, Receptionist |
| UC-02 | Consult a patient by identifier | Administrator, Receptionist, Doctor; Patient (own record only) |
| UC-03 | Search patients by DNI, first name, or last name | Administrator, Receptionist, Doctor |
| UC-04 | List all patients, optionally including inactive ones | Administrator, Receptionist, Doctor |
| UC-05 | Modify a patient's personal information | Administrator, Receptionist |
| UC-06 | Change a patient's DNI through the administrative flow | Administrator |
| UC-07 | Deactivate a patient | Administrator, Receptionist |
| UC-08 | Reactivate a patient | Administrator |
| UC-09 | Associate, replace, or remove a patient's linked user account | Administrator, Receptionist |
| UC-10 | Consult the appointments associated with a patient | Administrator, Receptionist, Doctor; Patient (own appointments only) |

### Main Flow (Happy Path)

1. An administrator or receptionist, authenticated with a valid session, registers a patient by providing first name, last name, DNI, date of birth, phone, email, and address.
2. The system normalizes the submitted values, validates that all seven fields are present and comply with their required formats and lengths, and verifies that the DNI is not already used by an active or inactive patient.
3. The system creates an active patient record with a unique auto-incremental integer identifier, populated `created_at` and `updated_at` timestamps, and a null `deactivated_at`.
4. Optionally, staff associate the patient with an existing user account that has the `patient` role. The system verifies the account before saving the association.
5. Staff or a doctor searches for patients by exact DNI or by partial first/last name (case-insensitive, combinable with AND), lists all patients (optionally including inactive patients for authorized staff), or consults a record directly by its identifier.
6. An administrator or receptionist modifies the patient's personal information using a partial update: only the submitted fields are changed, and the system reapplies normalization and validation rules to those fields. Changing the DNI through standard modification is not allowed.
7. When a DNI must be corrected, only an administrator may use the separate administrative DNI-change flow, which validates format and uniqueness against all patient records.
8. Staff consults the patient's appointments. The system returns all appointments associated with the patient using the requested `asc` or `desc` order (default `desc`), or reports an explicit dependency error if the appointments source cannot be reached.
9. When a patient is no longer active, an administrator or receptionist deactivates the record. The record becomes inactive with `deactivated_at` populated, remains stored indefinitely with its historical information and appointments, and is excluded from active searches.
10. An administrator can reactivate an inactive patient, returning the record to active status and clearing `deactivated_at`.
11. If the patient has a linked user account, the patient can authenticate through the authentication system and view only their own patient record and appointment history in read-only mode, including when the record is inactive. If the linked account ceases to have the `patient` role, the association is automatically revoked and the patient record is preserved intact.

## 3. Business Rules

### Patient Data and Validation

- **BR-01 — Patient record content:** a patient record contains first name, last name, DNI, date of birth, phone, email, address, an active/inactive status, the timestamps `created_at`, `updated_at`, and `deactivated_at` (null while the patient is active), and a system-assigned unique identifier. The identifier is an auto-incremental integer.
- **BR-02 — Required fields:** all seven personal fields (first name, last name, DNI, date of birth, phone, email, and address) are mandatory for registration. A record with a missing field, an empty field, or a field containing only whitespace cannot be created or saved.
- **BR-03 — Input normalization:** leading and trailing spaces are removed from first name, last name, DNI, phone, and address before validation and storage. Email is normalized to lower case and stripped of spaces before validation and storage.
- **BR-04 — Maximum lengths:** every text field has a maximum length of 255 characters, in addition to the fixed formats defined below.
- **BR-05 — DNI format:** DNI must be exactly 7 numeric digits after normalization. It is treated as an exact seven-digit sequence, so leading zeros are significant.
- **BR-06 — Date of birth:** date of birth must be a valid calendar date and cannot be in the future. Date coherence is validated. No guardianship or legal-representative rules are included in this version.
- **BR-07 — Phone format:** phone must be exactly 10 numeric digits after normalization. Phone does not have to be unique; different patients may share the same phone.
- **BR-08 — Email format:** email must have a valid email format after normalization. Email does not have to be unique; different patients may share the same email.
- **BR-09 — Names:** first name and last name must be non-empty after normalization, must not exceed 255 characters, and have no additional format restriction.
- **BR-10 — Address:** address must be non-empty after normalization, must not exceed 255 characters, and has no additional format restriction.

### Duplicate Prevention

- **BR-11 — DNI uniqueness:** DNI must be unique across all patient records, including both active and inactive patients.
- **BR-12 — Duplicate DNI on registration:** a registration attempt using a DNI that already belongs to any patient, active or inactive, is rejected. No new patient record is created and the existing record is not modified.
- **BR-13 — Duplicate DNI on modification:** changing a patient's DNI to a value that belongs to another patient, active or inactive, is rejected. The patient record remains unchanged. This rule applies to any administrative DNI-change flow as well as to any other operation that attempts to change a DNI.
- **BR-14 — Concurrent uniqueness:** when multiple operations attempt to claim the same DNI, only one can succeed; the others are rejected as duplicates and leave no partial changes.

### Patient Lifecycle

- **BR-15 — Initial status and timestamps:** a newly registered patient is active, has `created_at` and `updated_at` populated, and has `deactivated_at` set to null.
- **BR-16 — Timestamp semantics:** `created_at` records creation and does not change. `updated_at` is refreshed on every successful change to the patient record. `deactivated_at` is set when the patient is deactivated and is cleared to null when the patient is reactivated or is active.
- **BR-17 — No physical deletion and indefinite retention:** patients are never physically deleted. "Deleting" a patient means deactivating the record. Deactivation preserves the patient's personal data, linked account reference, and appointment history indefinitely for historical integrity. Only status and basic timestamps are retained; a detailed per-field audit history is not required.
- **BR-18 — Effects of deactivation:** an inactive patient is excluded from search results and from listings unless inactive patients are explicitly included by authorized staff, cannot be modified, and cannot receive new appointments. Their record and appointment history remain available for historical consultation by authorized staff. A linked patient account can consult its own inactive record and appointment history in read-only mode, but cannot request new appointments or modifications to that record.
- **BR-19 — Deactivation does not affect the user account:** deactivating a patient record does not delete or modify the linked user account in the authentication system.
- **BR-20 — Editing eligibility:** standard patient modification applies only to active patients. Modification attempts on inactive patients are rejected without changes.
- **BR-21 — Deactivating an already inactive patient:** if staff attempt to deactivate a patient who is already inactive, the operation fails with an error indicating an invalid state, and the record remains unchanged.
- **BR-22 — Reactivation:** only an administrator can reactivate a patient. Reactivation applies only to an inactive patient and returns the record to active status with `deactivated_at` cleared to null. Attempts to reactivate an active patient are rejected as an invalid state. If the patient has a linked account and that account is already linked to another patient record, reactivation is rejected with a conflict and the patient remains inactive.
- **BR-23 — Reactivation effect:** a reactivated patient becomes active again and is once again eligible for standard modification, default search results, active listings, and new appointments.
- **BR-24 — Non-existent patient:** consulting, modifying, deactivating, reactivating, changing the DNI of, or requesting appointments for a patient identifier that does not exist is rejected as not found (404), except that a search with no matches returns an empty list.

### Association with User Accounts

- **BR-25 — Optional association:** a patient may exist without a linked user account. Registering a patient never creates an authentication account.
- **BR-26 — Association target:** when an association exists, it refers to an existing user account that has the `patient` role. The patient's email does not need to match the account's email. The association does not change the account's credentials, role, or ownership.
- **BR-27 — One-to-one association:** the association is optional and one-to-one across all patient records, active and inactive: each patient record may have at most one linked user account, and a user account may not be linked to more than one patient record. A historical link to an inactive patient remains reserved and cannot be reassigned to another patient record.
- **BR-28 — Managing the association:** an administrator or receptionist can establish, replace, or remove a patient's linked account after registration, and may also establish it during registration. Removing the association leaves the patient record unchanged.
- **BR-29 — Invalid association target:** an attempt to associate a patient with a user account that does not exist or that does not have the `patient` role is rejected, and the patient creation or modification is not saved.
- **BR-30 — Account-verification failure:** if the authentication system cannot be reached to verify the account while creating or modifying a link, the operation fails with an explicit dependency error. A link is never stored without successful verification, and a registration or modification that depends on that link is not saved.
- **BR-31 — Automatic revocation on role change:** if a linked user account ceases to have the `patient` role after the association is created, the association is automatically revoked and the patient record is marked as unlinked. The patient's medical record is preserved intact. Access through the `patient` role to that record is denied. If the account later regains the `patient` role, the association is not restored automatically; authorized staff must establish it again.
- **BR-32 — Patient access derives from the link:** a user with the `patient` role can access patient functionality only through the patient record associated with their account. A patient account without a linked record receives no patient data.
- **BR-33 — Patient permissions:** a linked patient can view only their own patient record and own appointments in read-only mode, including when the record is inactive. A patient cannot search or list patient records, view another patient's record or appointments, modify any patient record (including their own), deactivate or reactivate patients, change a DNI, manage account associations, or request new appointments for an inactive patient.

### Authorization

- **BR-34 — Authentication required:** every patient operation requires an authenticated session. Requests without a valid session are rejected as unauthenticated (401) and produce no changes.
- **BR-35 — Administrator permissions:** administrators can register, consult, search, list (including inactive patients), modify, deactivate, reactivate, execute the administrative DNI-change flow, associate/replace/remove linked accounts, and consult the appointments of any patient, including historical consultation of inactive patients.
- **BR-36 — Receptionist permissions:** receptionists can register, consult, search, list (including inactive patients), modify, deactivate, associate/replace/remove linked accounts, and consult the appointments of any patient, including historical consultation of inactive patients. Receptionists cannot reactivate patients or execute the administrative DNI-change flow.
- **BR-37 — Doctor permissions:** doctors can consult patients by identifier, search patients, list patients (including inactive patients), and consult the appointments of any patient, including historical consultation of inactive patients. Doctors cannot register, modify, deactivate, reactivate, or change DNIs for patients, or manage account associations.
- **BR-38 — Patient permissions:** patient permissions are limited to BR-33; any other patient operation is rejected as forbidden (403).
- **BR-39 — Forbidden operations:** an authenticated user attempting an operation outside their role receives a forbidden result (403), and no data is disclosed or changed.
- **BR-40 — Credential confidentiality:** responses never expose authentication credentials or credential representations from the authentication system.

### Consultation, Search, and Listing

- **BR-41 — Patient responses:** patient data returned by consultation, search, or listing includes the patient's personal information and status, the timestamps `created_at`, `updated_at`, and `deactivated_at` (null when active), plus an opaque, optional reference to the linked account identifier when an association exists. Credentials are never included.
- **BR-42 — Consultation by identifier:** authorized staff and doctors can consult a patient's personal record by the patient's system identifier, including inactive patients for historical purposes.
- **BR-43 — Search criteria:** patients can be searched by DNI, first name, or last name. DNI matching is exact after normalization. First-name and last-name matching are partial and case-insensitive. Criteria can be combined with logical AND. A search with no criteria returns all active patients.
- **BR-44 — Active-only search results:** searches return only active patients. Inactive patients are excluded even when they match the search criteria.
- **BR-45 — Search ordering and pagination:** search results are ordered by last name ascending and then by first name ascending. No pagination is applied at this time.
- **BR-46 — No search matches:** if a search matches no patients, the result is a successful empty list, not an error.
- **BR-47 — Separate list-all operation:** a separate operation lists all patients. By default, it returns only active patients in the same order as search (last name ascending, then first name ascending) with no pagination. An option to include inactive patients is available only to authorized staff (administrators, receptionists, and doctors).
- **BR-48 — Not-found consultation:** consulting a patient identifier that does not exist results in a not-found response (404).
- **BR-49 — Patient self-consultation:** a patient with a linked account can consult their own record without a search. The system must not reveal any other patient's data.

### Modification and Administrative DNI Change

- **BR-50 — Partial update:** modifying a patient changes only the fields supplied in the operation; omitted fields remain unchanged.
- **BR-51 — Empty modification:** a modification request that supplies no fields is rejected and changes nothing.
- **BR-52 — Validation on modification:** every supplied field must satisfy the normalization, format, required-field, and maximum-length rules. Required fields cannot be cleared or set to empty. If any supplied field is invalid, the whole modification is rejected and no field is changed.
- **BR-53 — DNI change restricted in standard modification:** the DNI cannot be changed through standard patient modification, and any attempt to supply a different DNI through that operation is rejected, including when made by an administrator.
- **BR-54 — Administrative DNI-change flow:** changing a DNI is allowed only through a separate operation executed by an administrator. Receptionists, doctors, and patients cannot execute it. The operation normalizes and validates that the new DNI is exactly 7 numeric digits and verifies that it does not exist in any active or inactive patient record. If valid and unique, only the DNI is changed (together with `updated_at`); otherwise the operation is rejected and the patient remains unchanged.

### Appointments Consultation

- **BR-55 — Appointment scope:** consulting a patient's appointments returns all appointments associated with that patient, including past and future appointments and all appointment statuses (such as scheduled, completed, and cancelled), without filters or pagination.
- **BR-56 — Appointment ordering:** the consultation accepts an optional order parameter with values `asc` or `desc`, defaulting to `desc`. With `desc`, appointments are returned newest first; with `asc`, oldest first. Any other value is rejected as a validation error.
- **BR-57 — Appointment payload:** each summarized appointment includes `appointment_id`, `scheduled_at`, `status`, `doctor_id`, `doctor_full_name`, `specialty_name` (or a `specialty` object containing `id` and `name`), and `patient_id`.
- **BR-58 — Appointment permissions:** administrators, receptionists, and doctors can consult the appointments of any patient. A patient can consult only the appointments of the patient record linked to their own account, including when the record is inactive.
- **BR-59 — Historical consultation:** staff authorized to consult appointments may do so for inactive patients. Deactivation does not remove or hide the patient's appointment history from authorized staff.
- **BR-60 — Appointment ownership:** appointment data is owned by the appointments source. This service does not create, modify, cancel, or otherwise alter appointments; it only exposes the appointments associated with a patient.
- **BR-61 — Appointment source failure:** if the appointments source cannot be reached or fails, the consultation must return an explicit dependency error. It must never be represented as a successful empty appointment list.
- **BR-62 — Patient without appointments:** when the patient exists and the appointments source responds successfully, but the patient has no associated appointments, the result is a successful empty appointment list.
- **BR-63 — Non-existent patient appointments:** requesting appointments for a patient identifier that does not exist results in not-found (404) and no appointment data is returned.
- **BR-64 — No partial appointment response:** an appointments dependency error must not be returned as an empty list or as a partially populated success.

### Error and Consistency Rules

- **BR-65 — Validation failure:** a registration, modification, or administrative DNI change with missing, empty, malformed, or non-unique data is rejected, and no patient record is created or altered.
- **BR-66 — Atomic operations:** a rejected registration, modification, DNI change, deactivation, reactivation, account-association, or account-removal attempt leaves the stored data unchanged.
- **BR-67 — Error distinction:** validation errors, duplicate DNI errors, invalid-state errors, conflict errors, forbidden operations, unauthenticated requests, not-found patients, and dependency failures must be distinguishable by the caller.

### Scope Limits

- **BR-68 — Out of scope:** physical deletion of patients, patient self-registration, patient self-editing, guardianship or legal-representative data, medical history or clinical data, appointment creation or cancellation, account and credential management, bulk import/export, notifications, pagination, and detailed per-field audit history are outside the scope of this functionality.

## 4. Scenarios

### Well Scenarios

**W-01 — Successful patient registration**
- **Context:** an authenticated administrator or receptionist provides a unique 7-digit numeric DNI and valid first name, last name, date of birth (not in the future), 10-digit numeric phone, valid email, and non-empty address of at most 255 characters.
- **When:** the staff member registers the patient.
- **So/Then:** the patient is created as active with an auto-incremental integer identifier, all seven personal fields are stored, `created_at` and `updated_at` are populated, `deactivated_at` is null, and no user account is required.

**W-02 — Registration with an existing linked patient account**
- **Context:** a user account with the `patient` role already exists in the authentication system, and an administrator or receptionist submits valid patient data together with an association to that account.
- **When:** the staff member registers the patient with the association.
- **So/Then:** the active patient record is created and linked to the existing account; the authentication account's credentials and role remain unchanged.

**W-03 — Registration without a user account**
- **Context:** an administrator or receptionist submits valid patient data and no account association.
- **When:** the staff member registers the patient.
- **So/Then:** the active patient record is created without a linked account.

**W-04 — Patients share an email or phone**
- **Context:** an active patient already uses a given email and phone, and another patient is registered with the same email and phone but a different unique DNI.
- **When:** the staff member registers the second patient.
- **So/Then:** registration succeeds because only DNI must be unique.

**W-05 — Input normalization**
- **Context:** staff submit a patient whose name, last name, DNI, phone, and address have leading or trailing spaces, and whose email contains spaces and mixed case.
- **When:** the patient is registered or modified.
- **So/Then:** the surrounding spaces are removed from names, DNI, phone, and address, and the email is lowercased and stripped of spaces before validation and storage.

**W-06 — Search by exact DNI**
- **Context:** active and inactive patients exist, and an authenticated administrator, receptionist, or doctor searches using a DNI, including possible surrounding spaces.
- **When:** the search is performed.
- **So/Then:** the DNI is normalized and matched exactly; only the matching active patient is included in the results, and any matching inactive patient is excluded.

**W-07 — Search by partial name with AND logic and ordering**
- **Context:** several patients exist with different first names and last names.
- **When:** an authorized staff member searches using a partial first name in any case and a partial last name in any case.
- **So/Then:** only active patients matching both criteria are returned, ordered by last name ascending and then first name ascending, with no pagination.

**W-08 — Search with no matches**
- **Context:** no active patient matches the supplied search criteria.
- **When:** an authorized staff member performs the search.
- **So/Then:** the operation succeeds with an empty list and does not return an error.

**W-09 — List all active patients**
- **Context:** active patients exist and an authorized staff member uses the separate list-all operation without requesting inactive patients.
- **When:** the list operation is performed.
- **So/Then:** all active patients are returned, ordered by last name ascending and then first name ascending, with no pagination; inactive patients are excluded.

**W-10 — List all patients including inactive ones**
- **Context:** active and inactive patients exist, and an authenticated administrator, receptionist, or doctor uses the separate list-all operation with the include-inactive option enabled.
- **When:** the list operation is performed.
- **So/Then:** both active and inactive patients are returned with the same default ordering and no pagination.

**W-11 — Consult patient by identifier**
- **Context:** an active or inactive patient exists with an optional linked account, and an authorized staff member or doctor requests the patient by identifier.
- **When:** the consultation is performed.
- **So/Then:** the patient's personal data and status are returned, including `created_at`, `updated_at`, and `deactivated_at` (null when active), plus an opaque optional reference to the linked account identifier when one exists, and no authentication credentials are disclosed.

**W-12 — Successful partial modification**
- **Context:** an active patient exists, and an administrator or receptionist submits a valid change to one or more personal fields while omitting the remaining fields, without including a DNI change.
- **When:** the staff member modifies the patient.
- **So/Then:** only the supplied fields are updated; omitted fields retain their previous values, `updated_at` is refreshed, and the patient's active status and identifier remain unchanged.

**W-13 — Administrative DNI change by an administrator**
- **Context:** an active or inactive patient exists, an administrator holds a valid admin session, and the new DNI is a valid 7-digit numeric value that belongs to no active or inactive patient record.
- **When:** the administrator executes the separate administrative DNI-change operation.
- **So/Then:** the patient's DNI is updated to the new value, `updated_at` is refreshed, and no other patient field is modified.

**W-14 — Link an account after registration**
- **Context:** an active patient has no linked account and an existing user account with the `patient` role exists.
- **When:** an administrator or receptionist associates the patient with that account.
- **So/Then:** the account is verified, the association is saved, and the patient record is otherwise unchanged.

**W-15 — Replace a linked account**
- **Context:** a patient is linked to account A, and account B exists with the `patient` role and is not linked to any other patient record.
- **When:** an administrator or receptionist replaces account A with account B for the patient.
- **So/Then:** the patient becomes linked to account B, account A is no longer linked to that patient, and the patient's personal data remains unchanged.

**W-16 — Remove a linked account**
- **Context:** a patient is linked to a user account.
- **When:** an administrator or receptionist removes the association.
- **So/Then:** the patient record remains unchanged except that it no longer has a linked account.

**W-17 — Deactivation of a patient**
- **Context:** an active patient exists, possibly with a linked account and appointment history.
- **When:** an administrator or receptionist deactivates the patient.
- **So/Then:** the patient becomes inactive, `deactivated_at` is set, `updated_at` is refreshed, the record, personal data, linked account reference, and appointment history are preserved indefinitely, and the patient is excluded from searches and default listings and cannot be modified or receive new appointments.

**W-18 — Historical consultation of an inactive patient**
- **Context:** a patient is inactive, and an authenticated administrator, receptionist, or doctor requests that patient's record or appointment history directly by identifier.
- **When:** the consultation is performed.
- **So/Then:** the historical record or appointment history is returned to the authorized staff member.

**W-19 — Reactivation of an inactive patient**
- **Context:** an inactive patient exists, no linked account is reserved by another patient record, and an administrator holds a valid admin session.
- **When:** the administrator reactivates the patient.
- **So/Then:** the patient becomes active, `deactivated_at` is cleared to null, `updated_at` is refreshed, and the patient is once again eligible for modification, active searches, default listings, and new appointments.

**W-20 — Inactive linked patient views their own data**
- **Context:** a patient with a linked account is inactive.
- **When:** the patient requests their own patient record or appointment history.
- **So/Then:** the request succeeds in read-only mode for the patient's own record and appointment history; no modification or new-appointment request is allowed.

**W-21 — Consult all appointments with default descending order**
- **Context:** an active or inactive patient has past, future, scheduled, completed, and cancelled appointments, and an authorized user requests the patient's appointments without an order parameter.
- **When:** the appointment consultation is performed.
- **So/Then:** all appointments associated with the patient are returned without filters or pagination, newest first, each including `appointment_id`, `scheduled_at`, `status`, `doctor_id`, `doctor_full_name`, `specialty_name` (or `specialty: { id, name }`), and `patient_id`.

**W-22 — Consult appointments in ascending order**
- **Context:** a patient has multiple appointments and an authorized user requests the patient's appointments with order `asc`.
- **When:** the appointment consultation is performed.
- **So/Then:** all appointments associated with the patient are returned oldest first, with the same summarized fields as the default consultation.

**W-23 — Patient without appointments**
- **Context:** a patient exists and the appointments source responds successfully with no appointments for that patient.
- **When:** an authorized user consults the patient's appointments.
- **So/Then:** the consultation succeeds with an empty appointment list.

**W-24 — Doctor consults a patient and their appointments**
- **Context:** a doctor is authenticated with a valid session and a patient exists.
- **When:** the doctor consults the patient by identifier, searches or lists patients, or requests the patient's appointments.
- **So/Then:** the requested read-only data is returned according to the doctor's permissions, including inactive patients when explicitly requested in the list-all operation.

**W-25 — Active patient views their own record**
- **Context:** a user with the `patient` role has an account linked to an active patient record.
- **When:** the patient requests their own patient information.
- **So/Then:** only the patient's own record, including its `created_at`, `updated_at`, and `deactivated_at` (null), is returned; no other patient's data is disclosed.

**W-26 — Active patient views their own appointments**
- **Context:** a user with the `patient` role has an account linked to an active patient record, and the appointments source is available.
- **When:** the patient requests their own appointments.
- **So/Then:** only the appointments associated with their linked patient record are returned.

**W-27 — Field at the maximum length**
- **Context:** a patient is registered or modified with a first name, last name, email, or address of exactly 255 characters and otherwise valid values.
- **When:** the operation is submitted.
- **So/Then:** the operation succeeds and the normalized value is stored.

**W-28 — Automatic revocation when the linked account loses the patient role**
- **Context:** a patient record is linked to a user account with the `patient` role, and that account's role later changes to a non-patient role.
- **When:** the role change takes effect for the linked account.
- **So/Then:** the association is automatically revoked and the patient record is marked as unlinked, the patient record remains intact, and self-service access through the patient role to that record is denied.

### Bad Scenarios

**B-01 — Registration with a missing required field**
- **Context:** an administrator or receptionist submits a registration missing at least one of the seven required personal fields.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid, no patient is created, and any linked-account association is not stored.

**B-02 — Registration with an empty or whitespace-only field**
- **Context:** a required field is empty or contains only whitespace.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created.

**B-03 — Registration with invalid DNI**
- **Context:** the DNI has fewer or more than 7 digits, or contains non-numeric characters after normalization.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created.

**B-04 — Registration with an invalid or future date of birth**
- **Context:** the date of birth is not a valid calendar date or is later than the current date.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created.

**B-05 — Registration with invalid phone**
- **Context:** the phone is not exactly 10 numeric digits after normalization.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created.

**B-06 — Registration with invalid email**
- **Context:** the email does not have a valid email format after normalization.
- **When:** the registration is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created.

**B-07 — Field exceeding 255 characters**
- **Context:** a first name, last name, email, or address exceeds 255 characters.
- **When:** a registration or modification is submitted.
- **So/Then:** the request is rejected as invalid and no patient is created or changed.

**B-08 — Registration with an active patient's DNI**
- **Context:** an active patient already has the submitted DNI.
- **When:** staff attempt to register a new patient with that DNI.
- **So/Then:** the request is rejected as a duplicate, no new patient is created, and the existing patient remains unchanged.

**B-09 — Registration with an inactive patient's DNI**
- **Context:** an inactive patient already has the submitted DNI.
- **When:** staff attempt to register a new patient with that DNI.
- **So/Then:** the request is rejected as a duplicate, no new patient is created, and the inactive record remains unchanged.

**B-10 — Standard modification attempts to change the DNI**
- **Context:** an active patient exists and an administrator or receptionist submits a standard modification containing a different DNI.
- **When:** the standard modification is submitted.
- **So/Then:** the request is rejected because DNI changes are not allowed through standard modification, and the patient remains unchanged.

**B-11 — Non-administrator attempts administrative DNI change**
- **Context:** a receptionist, doctor, or patient holds a valid session and a patient exists.
- **When:** that user attempts to execute the administrative DNI-change operation.
- **So/Then:** the request is rejected as forbidden (403), and the patient's DNI remains unchanged.

**B-12 — Administrative DNI change to an existing DNI**
- **Context:** an administrator holds a valid admin session and the requested new DNI already belongs to another active or inactive patient.
- **When:** the administrative DNI-change operation is submitted.
- **So/Then:** the request is rejected as a duplicate, and the patient's DNI remains unchanged.

**B-13 — Administrative DNI change with invalid format**
- **Context:** an administrator submits an administrative DNI change with a new DNI that is not exactly 7 numeric digits after normalization.
- **When:** the operation is submitted.
- **So/Then:** the request is rejected as invalid and the patient's DNI remains unchanged.

**B-14 — Modification of an inactive patient**
- **Context:** a patient is inactive.
- **When:** an administrator or receptionist attempts to modify the patient's personal data through standard modification.
- **So/Then:** the modification is rejected and the inactive record remains unchanged.

**B-15 — Modification of a non-existent patient**
- **Context:** no patient exists for the submitted identifier.
- **When:** an administrator or receptionist attempts to modify that patient.
- **So/Then:** the request is rejected as not found (404) and no record is created or changed.

**B-16 — Deactivation of a non-existent patient**
- **Context:** no patient exists for the submitted identifier.
- **When:** an administrator or receptionist attempts to deactivate that patient.
- **So/Then:** the request is rejected as not found (404) and no record is created or changed.

**B-17 — Deactivating an already inactive patient**
- **Context:** a patient is already inactive.
- **When:** an administrator or receptionist attempts to deactivate the patient again.
- **So/Then:** the request is rejected with an invalid-state error, and the inactive record remains unchanged.

**B-18 — Non-administrator attempts reactivation**
- **Context:** an inactive patient exists and a receptionist, doctor, or patient holds a valid session.
- **When:** that user attempts to reactivate the patient.
- **So/Then:** the request is rejected as forbidden (403) and the patient remains inactive.

**B-19 — Reactivating an already active patient**
- **Context:** a patient is active and an administrator holds a valid admin session.
- **When:** the administrator attempts to reactivate the patient.
- **So/Then:** the request is rejected with an invalid-state error and the patient remains active and unchanged.

**B-20 — Reactivation conflicts with an already linked account**
- **Context:** an inactive patient has a linked user account, and that account is already linked to another patient record.
- **When:** an administrator attempts to reactivate the inactive patient.
- **So/Then:** the request is rejected with a conflict, and the patient remains inactive with its data unchanged.

**B-21 — Association with a non-existent user account**
- **Context:** staff submit a patient registration or association change that references a user account that does not exist in the authentication system.
- **When:** the operation is submitted.
- **So/Then:** the request is rejected, no patient is created, and no existing patient is modified.

**B-22 — Association with a non-patient account**
- **Context:** staff submit a patient registration or association change that references an existing user account whose role is not `patient`.
- **When:** the operation is submitted.
- **So/Then:** the request is rejected, and no patient is created or modified.

**B-23 — Association with an account already linked to another record**
- **Context:** a user account is already linked to any patient record, active or inactive, and staff attempt to link the same account to another patient.
- **When:** the association or replacement is submitted.
- **So/Then:** the request is rejected, and no association is changed.

**B-24 — Account verification unavailable**
- **Context:** staff attempt to create or modify a linked account association while the authentication system cannot verify the account.
- **When:** the operation is submitted.
- **So/Then:** the operation fails with an explicit dependency error; no unverified link is stored, and no patient record is created or modified.

**B-25 — Unauthorized roles attempt account association changes**
- **Context:** a doctor or patient holds a valid session and a patient exists.
- **When:** the user attempts to associate, replace, or remove the patient's linked account.
- **So/Then:** the request is rejected as forbidden (403), and the association remains unchanged.

**B-26 — Unauthenticated patient operation**
- **Context:** a request for any patient operation is made without a valid authenticated session, or with an invalid or expired session.
- **When:** the operation is attempted.
- **So/Then:** the request is rejected as unauthenticated (401), no data is disclosed, and no change is made.

**B-27 — Doctor attempts a patient mutation**
- **Context:** a doctor holds a valid session.
- **When:** the doctor attempts to register, modify, deactivate, reactivate, or change the DNI of a patient.
- **So/Then:** the request is rejected as forbidden (403) and no change is made.

**B-28 — Patient attempts to edit a record**
- **Context:** a patient has a linked account and a valid session.
- **When:** the patient attempts to modify their own patient data, whether active or inactive.
- **So/Then:** the request is rejected as forbidden (403) and the record remains unchanged.

**B-29 — Patient attempts to access another patient or use search/listing**
- **Context:** a patient has a linked account and a valid session.
- **When:** the patient attempts to consult another patient's record or appointments, or attempts to search or list patients.
- **So/Then:** the request is rejected as forbidden (403), and no patient data is disclosed.

**B-30 — Patient account without a linked patient record**
- **Context:** an authenticated user with the `patient` role has no linked patient record.
- **When:** the user attempts to consult their own patient record or appointments.
- **So/Then:** the request is rejected without returning patient or appointment data.

**B-31 — Partial modification with no fields**
- **Context:** an active patient exists and an administrator or receptionist submits a modification containing no fields.
- **When:** the modification is submitted.
- **So/Then:** the request is rejected and the patient remains unchanged.

**B-32 — Partial modification sets a required field to empty**
- **Context:** an active patient exists and a modification supplies a null, empty, or whitespace-only value for a required field.
- **When:** the modification is submitted.
- **So/Then:** the request is rejected as invalid and no field is changed.

**B-33 — Consultation of a non-existent patient**
- **Context:** no patient exists for the submitted identifier.
- **When:** an authorized user requests that patient's record.
- **So/Then:** the request is rejected as not found (404) and no data is returned.

**B-34 — Appointments source unavailable**
- **Context:** a patient exists, but the appointments source cannot be reached or fails.
- **When:** an authorized user requests the patient's appointments.
- **So/Then:** the request returns an explicit dependency error and does not return an empty list or partial appointment data.

**B-35 — Appointment consultation for a non-existent patient**
- **Context:** no patient exists for the submitted identifier.
- **When:** an authorized user requests that patient's appointments.
- **So/Then:** the request is rejected as not found (404) and no appointment data is returned.

**B-36 — Invalid appointment order parameter**
- **Context:** a patient exists and an authorized user requests appointments with an order value other than `asc` or `desc`.
- **When:** the appointment consultation is performed.
- **So/Then:** the request is rejected as a validation error and no appointment data is returned.

**B-37 — Inactive patient requests a new appointment**
- **Context:** a patient is inactive, regardless of whether a linked account exists.
- **When:** a new appointment is requested for that patient.
- **So/Then:** the request cannot proceed because inactive patients cannot receive new appointments, and the patient record remains unchanged.

## 5. [NECESITA ACLARACIÓN]

No quedan puntos pendientes de aclaración. Todas las dudas planteadas fueron resueltas e incorporadas en esta especificación.
