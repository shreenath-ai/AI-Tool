# Privacy review for the invitation pilot

Status on 13 December 2026 — local draft. The user-facing text is in [static/privacy.html](../static/privacy.html). Recheck it against the deployed configuration before inviting users. This is an engineering inventory, not a legal determination.

## Decisions for the founder

Decided on 14 December 2026: operator is the founder, living in Germany (EU, so GDPR applies to the operator; the supervisory authority is the German data protection authority for the founder's state), with a new project contact email (to create). Users are mainly Indian and other international students studying abroad (UK/EU, USA/Canada/Australia), some in India, 18 or older. Hosting: Oracle Cloud Always Free, home region UK South (London), so UK/EU students' data stays in the UK. Unused beta accounts and their documents are kept until the beta ends, then deleted (end date still to set). Web search stays off. Still open: the email, the beta end date, and a GDPR check of the privacy notice and consent form.


- Identify the operator, support and privacy contact, intended countries, participant age range and hosting region. Provide a working request channel before collecting student documents.
- For each purpose, document the applicable lawful basis, required data, recipients, transfer arrangements, retention, access and deletion process. Have qualified counsel review applicable rights, complaints, withdrawal and any other required notices for the actual pilot. See the [European Commission information guide](https://commission.europa.eu/law/law-topic/data-protection/information-individuals_en).
- Decide expiry for dormant accounts, audit data, aggregate quota records and deletion IDs. Define how a user can correct or remove account records. Test deletion of a reference that appears in another report. Its excerpts can outlive the original file.
- Confirm host, proxy and backup logs, access controls, encryption, off-host recovery and deletion after restore. A seven-day cleanup schedule does not guarantee erasure from every copy within seven days.
- Keep optional web search unconfigured until the actual plan, terms, subprocessors, query retention and permitted content are reviewed. Keep pay-as-you-go off. Record who approved each external service.

## Provider review

The current adapter calls the standard Tavily Search endpoint with basic search, up to eight selected queries, and answer generation disabled. The app fetches public source pages separately. The app’s quota is local. No service account or billing setting was verified during this review.

- [Permitted use](https://help.tavily.com/articles/5880393096-permitted-use-customer-applications) describes the free plan as usable in commercial applications within its restrictions. This is not clearance to share student material.
- [Privacy policy](https://www.tavily.com/privacy) describes query handling and possible use of search index partners. Check the [service terms](https://www.tavily.com/terms) for the applicable agreement and scope of any AI features. Do not assume a zero-retention contract or a general prohibition on provider training.
- [EU endpoint information](https://www.tavily.com/eu) describes an optional offering. The existing adapter uses api.tavily.com. Do not advertise EU-only processing.

## Verify against the app

1. Inspect writinglab/main.py and db.py for account creation, sessions, login throttling, invitation codes, file storage and audit fields.
2. Follow the version and job records through task.py, sources.py and rewriter.py. Ensure detector-only submissions carry no references, URLs or search queries from the page.
3. Confirm that edits to excerpts, version changes and completed submissions invalidate search approval. Verify no real search occurs during UI tests.
4. Check maintenance.py and worker.py for expiry and backup timing. Test an offline worker, outstanding results and cross-document reference excerpts before making retention guarantees.
5. Check browser downloads, shared-device sign-out, mobile navigation, parser isolation and recovery with synthetic material. Review the security branch separately before deployment.
