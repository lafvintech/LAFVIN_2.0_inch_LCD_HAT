.. _appendix:
.. _command-reference:

Command Reference
========================================================================

Run these commands on the Raspberry Pi from the account you use to sign in
to the desktop. Run Python scripts from the project root directory, which
contains ``install.py``.

.. list-table::
   :header-rows: 1
   :widths: 30 70
   :class: kit-overview-table

   * - Task
     - Command
   * - Check before the first installation
     - ``python3 install.py --check``
   * - Install or update the software
     - ``python3 install.py``
   * - Check the HAT status
     - ``lafvin-lcd-hat status``
   * - Switch to normal mode
     - ``sudo lafvin-lcd-hat mode normal``
   * - Switch back to HAT mode
     - ``sudo lafvin-lcd-hat mode hat``
   * - View the HAT service log for this boot
     - ``sudo journalctl -u lafvin-lcd-hat -b --no-pager``
   * - Uninstall and keep custom settings
     - ``python3 install.py --uninstall``

If the software is already installed, run the installation check with
``sudo``. Use SSH or a text console to switch modes or uninstall.
Run ``sudo reboot`` after a successful installation, update, mode change,
or uninstall. The ``configured_mode`` field shows the saved mode, which
takes effect after rebooting.

For full instructions, see :ref:`Install the Software <installation>`,
:ref:`Update the Software <maintenance>`, or
:ref:`Switch Display Modes <mode-switching>`. You can also look up
:ref:`desktop scaling <parameters>`, :ref:`SPI frequency <spi-frequency>`,
and how to :ref:`collect logs <trouble-collect>`.

Alternative Commands
------------------------------------------------------------------------

If the installed command is out of date, use ``python3 hatctl.py status``
from the project root to check the status, or run
``sudo python3 hatctl.py mode normal`` to switch to normal mode. To switch
back to HAT mode, replace ``normal`` with ``hat``. If the system still uses
the old ``lb020.service``, run the installer first to migrate it. If you
specified ``--user`` or ``--user-config`` during installation, reuse the
same options when switching modes or uninstalling.

Run ``sudo python3 uninstall.py --check`` to preview a full uninstall.
If the source directory is missing, run
``sudo python3 /opt/lb020/uninstall.py --user DESKTOP_USERNAME``. Replace
``DESKTOP_USERNAME`` with your actual desktop username. This command
performs a full uninstall. Back up any custom settings first as described
in :ref:`Uninstall the Software <maintenance-uninstall>`.

Game and Examples
------------------------------------------------------------------------

See :ref:`Snake troubleshooting <snake-recovery>` for recovery steps, the
four-corner test pattern, and help with slow gameplay. Run
``python3 games/snake.py --help`` from the project root for game options.
See the :ref:`Buttons and RGB Example <development>` for how to run and
exit the example.
