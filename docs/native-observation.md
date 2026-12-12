# Native CatCopy observation reader

## Current release context

Native observation acquisition, canonical receipt
verification, publication chronology, event-driven
delivery, owned watcher lifecycle and application
integration are implemented.

Native headless operation has passed actual
production deployment qualification.

The packaged application includes the native modules.

The presentation-only mode prevents normal desktop
launches from introducing another historical writer.

The following sections retain chronological
development milestones and their original limitations.
Earlier outstanding-work statements are not the
current deployment status.

Current limitations include representative-payload
selection rather than full bundle archival, in-memory
acquisition of the representative payload, store-local
chronology and runtime-local bounded pending evidence.

Multiple independently launched consumers are not
prohibited by the application itself.

See the repository README for current mode selection
and deployment guidance.


NativeObservationReader acquires retained user
clipboard publications using the CatCopy native CLI.

Publication identity, representation length and
SHA-256 are validated before classification.

Existing ClipboardPayloadReader classification is
reused through an immutable-content Qt-compatible
clipboard view.

Classification prioritizes image, URI list, audio
and plain text, consistent with the existing reader.

When no preferred representation is available,
the native default representation is selected.

Semantic classification metadata and original MIME
representation identity are kept distinct.

The historical payload remains the exact verified
native representation bytes.

In particular, URI-list line endings and encoding
are not replaced with normalized URL strings.

Unknown binary observations preserve original
bytes and obtain an exact representation length.

Reading does not implicitly acknowledge delivery.

Acknowledgement is a separate explicit operation.
The eventual production consumer must validate a
matching successful Register receipt first.

## Scope and limitations

The current reader selects one representative
payload for existing Register schema compatibility.
It does not archive every bundle representation.

All available native MIME declarations remain
visible in classification metadata.

Payload acquisition currently buffers the selected
representation in memory, consistent with the
existing ClipboardBytes observation interface.

Image decoding uses Qt. Representation byte
integrity does not establish image format validity.

Observation time currently reflects classification
time, not original native publication time.

Production application lifecycle and existing
graphical Register writer remain unchanged.

Event-driven delivery, chronological metadata,
Register receipt integration and migration remain
separate implementation requirements.

## Canonical native delivery

JarriClipboardRegister.record_native reuses the
existing Register ingestion implementation while
supplying the native publication identity.

The returned canonical receipt must match the
publication identity, original content digest
and byte count.

NativeDelivery coordinates retained acquisition,
canonical ingestion and acknowledgement.

Acquisition or ingestion failures leave pending
evidence untouched.

Acknowledgement failure is distinguished from
ingestion failure. A subsequent delivery can
recover the original canonical Register receipt.

The coordinator performs a finite pending drain.
It does not introduce polling, automatic retry
loops, additional databases or exclusive claims.

The existing graphical ingestion interface and
FIFO Register writer remain unchanged.

Actual multimedia delivery is qualified against
isolated native and canonical Register storage.

The production application does not yet invoke
NativeDelivery.

Publication chronology, event-driven scheduling,
complete privacy propagation and deployment
remain outstanding.

Only the representative native payload is stored
under the existing Register observation contract.

## Original publication chronology

Native observations optionally include a validated
PublicationChronology object containing the native
store-local sequence, UTC seconds and nanoseconds.

Incomplete or malformed chronology is rejected.

Legacy metadata without chronology remains supported.

The original nanosecond timestamp is preserved in
the native observation object.

Register ingestion uses its existing observed-at-utc
parameter, formatted as UTC with microsecond precision.

Sub-microsecond precision is truncated when projecting
the original timestamp into the Register contract.

Successful native receipts must match the submitted
original publication timestamp before acknowledgement.

Delayed delivery therefore does not replace publication
time with ingestion time.

Native pending enumeration provides publication order.

Successful sequential delivery preserves that order
in canonical observation IDs.

Idempotent replay preserves the original observation
identity and publication timestamp.

### Remaining limitations

Register observation IDs still represent ingestion
order. Out-of-order delivery following an earlier
failed observation is not corrected by this change.

Native sequence and original representation MIME
are not yet persisted as independent canonical
Register receipt attributes.

A legacy observation without native chronology uses
the existing Register ingestion-time behaviour.

Store-local sequence is not globally comparable
across independent stores or runtime resets.

Production native ingestion remains disabled.

## Canonical native publication provenance

ClipboardBytes forwards the original representation
MIME declaration independently of semantic MIME.

Native publication sequence, UTC seconds and
nanoseconds are forwarded without precision loss.

Register persists these values in its canonical
publication_provenance table.

The native Register adapter requires exact returned
provenance, including matching value types, before
reporting successful ingestion.

Missing, incomplete or conflicting provenance
prevents acknowledgement of retained evidence.

Existing graphical ingestion remains unchanged.

Actual integration acceptance covers:

- Distinct representation and semantic MIME.
- Exact original content retrieval.
- Permanent nanosecond chronology.
- Provenance-preserving idempotent replay.
- Delayed ingestion of earlier publications.

Canonical ingestion IDs remain ingestion-order
identifiers. Native chronology remains available
even when delivery order differs from publication
order.

Native sequences are store-local, not globally
comparable.

The current provenance contract stores the selected
representative payload, not every representation
in a multi-representation bundle.

Previously committed native receipts without
provenance are not silently backfilled.

The production application lifecycle remains
unchanged. Native delivery requires the qualified
Register implementation.

## Event-driven native delivery controller

NativeConsumer owns one native CatCopy watch child
through QProcess.

The initial pending drain occurs after the native
subscription announces readiness.

Changed, cleared and resync notifications invalidate
the previous pending namespace snapshot.

A single delivery worker processes retained identities
outside the graphical event loop.

Notifications received during delivery are coalesced.
Another finite drain follows when necessary.

Healthy idle operation does not periodically enumerate
pending observations.

Delivery failures activate a single-shot exponential
backoff timer. Successful delivery resets the delay.

Watcher termination activates an independent bounded
restart backoff. A restarted subscription drains the
pending namespace after readiness.

Shutdown stops new delivery, stops both timers,
terminates the owned watcher and allows the current
delivery transaction to finish.

Unstarted observations remain pending.

The watcher is an application-owned child, not an
independent system service.

No additional database or history authority is added.

### Limitations

The existing subprocess timeouts bound individual
acquisition and ingestion operations. Shutdown may
wait for a currently active delivery transaction.

Native watch invalidations refer to selection state,
not individual publication identities.

A permanently corrupt pending namespace can prevent
enumeration and requires explicit remediation.

Backoff retries continue while unresolved failures
exist. Healthy operation has no retry timer.

Resource usage and watcher termination under forced
parent death remain to be qualified.

The controller is not yet activated by the production
ClipboardBytes application lifecycle.

## Native application lifecycle

ClipboardBytes supports an explicit native-history mode:

    clipboardbytes --native-history

For history-only operation:

    clipboardbytes --headless --native-history

Native headless operation uses QCoreApplication.
It does not initialize graphical clipboard acquisition
or the legacy graphical Register writer.

Native graphical operation retains the existing
presentation interface but does not emit historical
Qt clipboard observations.

Graphical presentation changes are coalesced through
the existing presentation timer.

Standalone and legacy graphical modes remain the
default and preserve their previous acquisition
semantics.

Native configuration accepts:

    CLIPBOARDBYTES_NATIVE_EXECUTABLE
    CLIPBOARDBYTES_NATIVE_REGISTER
    CATCOPY_STORE

The native executable defaults to the catcopy-native
executable resolved through PATH.

The Register executable defaults to the existing
deployed Register path.

Explicit executable and store paths must be absolute.

Missing native dependencies prevent startup.
Native-history mode never silently falls back to
legacy graphical history acquisition.

The native controller belongs to the application
lifecycle and is closed during graceful application
shutdown.

### Remaining deployment boundaries

The production startup configuration is unchanged.

Packaging must include the newly introduced native
Python modules.

The qualified Register executable must be deployed
before native history is enabled.

Native privacy propagation, publisher interruption
qualification, forced parent termination and actual
resource measurements remain outstanding.

Normal graphical presentation remains dependent on
the graphical interoperability adapter.

Multiple independently launched consumers are not
prevented by this application mode. Canonical native
receipts provide idempotent ingestion, but production
startup should establish one active history consumer.

No periodic application signal-check timer is added.
Graceful external process termination and forced
termination require separate lifecycle qualification.

## Forced watcher lifetime containment

NativeConsumer starts CatCopy with --watch-owned.

The native watcher monitors its communication pipe
alongside kernel selection notifications.

Closing the application's read endpoint terminates
the watcher without further clipboard activity.

Forced-parent-death acceptance uses actual QProcess
ownership, SIGKILL and Linux pidfd process identity.

No parent PID polling, periodic lifetime timer or
additional supervision daemon is introduced.

The native executable must support --watch-owned.

This qualification concerns the idle notification
watcher. Interruption of active delivery transactions
continues to rely on retained evidence and canonical
idempotent Register receipts.
