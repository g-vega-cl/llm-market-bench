"""Trade broadcast package: outbox drain, message rendering, transports.

The database side lives in
``supabase/migrations/20261205120000_create_trade_broadcast_outbox.sql``; this
package never writes to ``trades`` and never decides *what* is broadcastable.
"""

# Deliberately no re-exports: the entrypoint is `python3 -m notifications.relay`,
# and importing it here loads the module twice and emits a RuntimeWarning.
