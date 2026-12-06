# Recall API reference

Generated from the running code by `backend/scripts/export_openapi.py`; the machine-readable schema is
[`openapi.json`](openapi.json) (open it in https://editor.swagger.io, or browse `/docs` on a running API).

Base URL in production: `https://recall-api-us.onrender.com`. Every route except `/health` and `/auth/*`
needs `Authorization: Bearer <token>` from `POST /auth/login` or `POST /auth/signup` when accounts are on
(D89). File links (`/entries/{id}/audio`, `/image`) also accept `?token=`. `/jobs/*` need the
`X-Jobs-Secret` header instead. Errors are JSON `{"detail": "..."}` with a 4xx or 5xx status.


## anchors

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/anchors` | List Anchors |  |  | 200 list of `AnchorOut` |
| `PUT` | `/anchors/{anchor_id}` | Set Anchor Date |  | `AnchorIn` | 200 `AnchorOut` |

## ask

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `POST` | `/ask` | Ask |  | `AskIn` | 200 `AskOut` |

## auth

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `POST` | `/auth/signup` | Sign Up |  | `SignUpIn` | 201 `SessionOut` |
| `POST` | `/auth/login` | Sign In |  | `SignInIn` | 200 `SessionOut` |
| `GET` | `/auth/me` | Me |  |  | 200 `MeOut` |
| `PUT` | `/auth/me/settings` | Update Settings |  | `UserSettings` | 200 `MeOut` |

## commitments

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/commitments` | List Commitments | `state`, `direction` |  | 200 list of `CommitmentOut` |
| `POST` | `/commitments/{commitment_id}/done` | Mark Done |  |  | 200 `CommitmentOut` |
| `GET` | `/dashboard` | Dashboard |  |  | 200 `DashboardOut` |

## conflicts

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/conflicts` | List Conflicts | `status` |  | 200 list of `ConflictOut` |
| `POST` | `/conflicts/{conflict_id}/resolve` | Resolve Conflict |  | `ResolveIn` | 200 `ConflictOut` |

## corrections

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `POST` | `/corrections/{correction_id}/apply` | Apply Correction |  |  | 200 `CorrectionOut` |
| `POST` | `/corrections/{correction_id}/dismiss` | Dismiss Correction |  |  | 200 `CorrectionOut` |

## entries

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `POST` | `/entries/voice` | Create From Voice |  | `Body_create_from_voice_entries_voice_post` | 201 `EntryOut` |
| `POST` | `/entries/text` | Create From Text |  | `TextEntryIn` | 201 `EntryOut` |
| `POST` | `/entries/screenshot` | Create From Screenshot |  | `Body_create_from_screenshot_entries_screenshot_post` | 201 `EntryOut` |
| `GET` | `/entries` | List Entries | `limit`, `offset` |  | 200 list of `EntryOut` |
| `GET` | `/entries/{entry_id}` | Get Entry |  |  | 200 `EntryOut` |
| `PATCH` | `/entries/{entry_id}` | Edit Entry |  | `EntryPatchIn` | 200 `EntryOut` |
| `DELETE` | `/entries/{entry_id}` | Delete Entry |  |  | 204  |
| `GET` | `/entries/{entry_id}/audio` | Get Audio |  |  | 200  |
| `GET` | `/entries/{entry_id}/image` | Get Image |  |  | 200  |
| `POST` | `/entries/{entry_id}/retry` | B4 (A4): run a failed entry through its pipeline again, e.g. after a model or network error. |  |  | 200 `EntryOut` |
| `GET` | `/entries/{entry_id}/review` | Get Review |  |  | 200 `ReviewOut` |
| `POST` | `/entries/{entry_id}/mentions/{mention_id}/hint` | F3 (A4): a model hint for an ambiguous name, checked by code. Shown only; never linked (R5). |  |  | 200 `HintOut` |
| `POST` | `/entries/{entry_id}/commit` | Commit Entry |  |  | 200 `EntryOut` |

## facts

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/facts/{fact_type}/{fact_id}/history` | Every version, oldest first. |  |  | 200 list of object |
| `PATCH` | `/facts/{fact_type}/{fact_id}` | Edit Fact |  | object | 200 object |

## inbox

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/inbox` | Inbox |  |  | 200 `InboxOut` |

## other

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/health` | Health |  |  | 200 object |

## people

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/people` | List People |  |  | 200 list of `PersonOut` |
| `GET` | `/people/{person_id}` | Get Person |  |  | 200 `PersonDetail` |
| `PATCH` | `/people/{person_id}` | Edit Person |  | `PersonEditIn` | 200 `PersonOut` |
| `POST` | `/people/{person_id}/merge` | Merge People |  | `MergeIn` | 200 `PersonOut` |
| `POST` | `/people/{person_id}/split` | Split Person |  | `SplitIn` | 200 `PersonOut` |

## privacy

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/export` | Export Data |  |  | 200 object |
| `DELETE` | `/me/data` | Delete My Data |  |  | 204  |

## reflections

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/reflections` | List Reflections |  |  | 200 list of `ReflectionOut` |
| `POST` | `/reflections` | Build Reflection |  |  | 200 `ReflectionOut` |
| `POST` | `/reflections/{reflection_id}/email` | Email Reflection |  |  | 200 `ReflectionOut` |
| `GET` | `/notifications` | List Notifications |  |  | 200 list of `NotificationOut` |
| `POST` | `/notifications/{notification_id}/read` | Read Notification |  |  | 204  |
| `POST` | `/notifications/read-all` | Read All |  |  | 204  |
| `POST` | `/jobs/weekly-reflections` | Builds last week's reflection for every user who asked for the email, and sends it once. |  |  | 200  |
| `POST` | `/jobs/reminders` | Stores today's reminders for every user and emails new ones to those who asked. |  |  | 200  |

## suggestions

| method | path | what it does | query | body | success |
|---|---|---|---|---|---|
| `GET` | `/suggestions` | List Suggestions | `status` |  | 200 list of `SuggestionOut` |
| `POST` | `/suggestions/{suggestion_id}/approve` | Approve Suggestion |  |  | 200 `SuggestionOut` |
| `POST` | `/suggestions/{suggestion_id}/dismiss` | Dismiss Suggestion |  |  | 200 `SuggestionOut` |

## Schemas

Request and response models are listed under `components.schemas` in `openapi.json`.
