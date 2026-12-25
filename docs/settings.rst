
:mod:`settings` Module
----------------------

.. automodule:: gluon.settings
    :members:
    :undoc-members:
    :show-inheritance:

Multipart form part limit
-------------------------

The maximum number of parts in a ``multipart/form-data`` request defaults
to 128. This limit counts individual multipart parts, including repeated
field names and file uploads, rather than unique field names.

Applications that handle large forms may require a higher limit.

To configure the default limit for a web2py instance, set the following
during instance initialization::

    from gluon.settings import global_settings

    global_settings.multipart_part_limit = 1024

Each request inherits the global limit when it is created. An application
can override this limit for an individual request, for example in an
early model::

    request.multipart_part_limit = 4096

The limit can also be configured selectively for specific controllers
or actions::

    if request.controller == "survey":
        request.multipart_part_limit = 4096

The request-level setting must be assigned before the first access to
``request.post_vars`` or ``request.vars``, or any other operation that
triggers POST parsing.

Changing the request-level limit does not affect other requests or the
global default.

The default behavior when the limit is exceeded remains unchanged:
successfully parsed parts are retained. Other multipart parser limits,
including memory limits, remain unaffected.

Use the lowest limit appropriate for the application to avoid
unnecessary exposure to resource exhaustion.