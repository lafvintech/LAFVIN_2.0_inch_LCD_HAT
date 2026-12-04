.. _troubleshooting:

Troubleshooting
========================================================================

Find the symptom below. If the issue persists, save the full error message
and :ref:`collect logs <trouble-collect>`.

.. _ssh-login-troubleshooting:

Unable to Log In over SSH
------------------------------------------------------------------------

* **Cannot reach the Raspberry Pi.** Make sure your computer and the
  Raspberry Pi are on the same local network. Find the Raspberry Pi's
  current IP address in your router's device list and retry using
  :ref:`First Boot and Login <first-boot-and-login>`. Use 2.4 GHz Wi-Fi
  with the Zero 2 W.
* **Connection refused.** Check that SSH was enabled in Raspberry Pi Imager.
  You can also connect an HDMI monitor and a USB keyboard, then run
  ``sudo raspi-config`` on the Raspberry Pi to enable SSH.
* **Username or password rejected.** Use the username and password you set
  in Raspberry Pi Imager.

The LCD Desktop Does Not Appear After Reboot
------------------------------------------------------------------------

Make sure the installation completed successfully and the Raspberry Pi has
rebooted, then run ``lafvin-lcd-hat status``.

1. If ``configured_mode`` is ``normal``, follow the steps to
   :ref:`switch back to HAT mode <mode-hat>` and reboot.
2. The ``display_driver`` field should show a path ending in
   ``panel-mipi-dbi-spi``. If it shows ``null`` or points to another driver,
   :ref:`collect a display report <trouble-collect>` and check
   ``spi_driver_bindings`` and ``kernel_display_log`` in ``desktop.json``.
3. If the driver is bound, make sure you are signed in to a labwc desktop
   session on Wayland. Raspberry Pi OS Lite has no desktop by default.
   If the screen is still blank, shut down the Raspberry Pi and disconnect
   power before checking the HAT's GPIO connection and power supply.
   See :ref:`Install the HAT <install-hat>`.

The LCD can work without ``/dev/spidev0.0`` when the kernel display driver
has claimed SPI0 CE0.

.. _lcd-flicker:

LCD Flickers or Stops Updating
------------------------------------------------------------------------

If you can still connect over SSH, run the following command from the
project root to lower the requested SPI frequency to 8 MHz.

.. code-block:: bash

   python3 install.py --spi-hz 8000000

Once the command succeeds, run ``sudo reboot`` and check the display.
The existing desktop scale stays in effect. See
:ref:`Requested SPI Frequency <spi-frequency>` for the available frequencies.

Desktop Orientation or Scaling Issues
------------------------------------------------------------------------

* **Orientation or scaling did not take effect.** Make sure you are signed
  in to the desktop account selected during installation. Desktop
  orientation takes effect after you sign in, so the boot screen may use a
  different orientation. The default location of the display configuration
  for that account is ``~/.config/kanshi/config``.
* **Windows extend past the screen edges.** Follow the
  :ref:`desktop scaling instructions <parameters>` to try 0.5. To restore
  the default, set it back to 0.8. A scale of 0.5 makes text smaller, and
  some apps may still have windows that are too large for the display.

If you run the installer from a different account, use ``--user`` to specify
the actual desktop account. If the original installation used a custom
configuration directory, supply the original path with ``--user-config``.

.. figure:: /img/product/clipping-browser.jpg
   :alt: A browser window extending past the edges of the LCD
   :width: 400px
   :align: center

   A browser window that extends beyond the visible area of the LCD.

Mouse or RGB Does Not Respond, or GPIO Is Busy
------------------------------------------------------------------------

1. Make sure HAT mode is active. Exit any game, button example, or
   ``hatctl.py run`` process still using the GPIO pins.
2. If you edited the :ref:`runtime settings <runtime-fields>`, check that
   the file is valid JSON. For mouse control, check that ``mouse_enabled``
   is ``true``. For input feedback, set ``rgb_mode`` to ``"activity"``.
3. Release the joystick and mouse buttons, then run
   ``sudo systemctl restart lafvin-lcd-hat``. If the problem persists, run
   ``systemctl status lafvin-lcd-hat --no-pager`` to check the service
   status and recent messages.

For ``/dev/uinput`` permission issues, use the HAT service log to diagnose
the problem and keep the device's existing permissions.

HDMI or VNC Still Has Issues After Removing the HAT
------------------------------------------------------------------------

The LCD boot configuration stays in place after you remove the HAT. Connect
over SSH, follow the steps to :ref:`switch to normal mode <mode-normal>`,
and reboot. If the issue persists, record the HDMI resolution and the type
of VNC service. Headless VNC needs a separately configured virtual output.

.. _snake-recovery:

Snake Troubleshooting
------------------------------------------------------------------------

* **The game fails to start.** Launch it from SSH or a text console, make
  sure HAT mode is active, and release all buttons. If the error mentions
  the old ``lb020.service``, run ``python3 install.py`` to migrate it.
* **The game reports a previous session that needs recovery.** Run the
  recovery command after the game exits.

  .. code-block:: bash

     sudo python3 games/snake.py --recover

* **The desktop does not return after quitting.** If the login screen
  appears, sign in again. If the screen stays blank after the game exits
  unexpectedly, run the recovery command above, then check the services
  with ``systemctl status display-manager lafvin-lcd-hat --no-pager``.
  Recovery uses the saved record to restart the services that were running
  before the game started.
* **The game is oriented incorrectly.** Run
  ``sudo python3 games/snake.py --test-pattern --duration 10``.
  Check that TL (top left) is red, TR (top right) is green, BL (bottom left)
  is yellow, and BR (bottom right) is white. All text and edges should be
  visible. The game's ``--rotate`` option controls game orientation separately.
* **The game stutters on the Zero 2 W.** Try
  ``sudo python3 games/snake.py --fps 5`` and compare the results. If it
  still stutters, run ``free -h`` and ``vmstat 1 61`` to record system load
  and swap activity.

Installation, Mode Switch, or Uninstall Fails
------------------------------------------------------------------------

* **The operation was interrupted.** If the affected files are untouched,
  retry with the original command and options. For
  ``An uninstall is incomplete``, finish the original uninstall before
  installing again or switching modes.
* **Configuration mismatch.** If you see
  ``Existing LCD trial differs or is incomplete`` or
  ``LCD setup changed or is incomplete``, save the error and copies of
  ``config.txt``, ``config.txt.lb020-before``, and
  ``lb020-drm-state.json`` from the boot directory (usually
  ``/boot/firmware/``), along with ``/var/lib/lb020-install/state.json``.
  Keep the originals and backups in place while you identify any changes
  made outside the installer.
* **The uninstall reports Retained.** Check what owns and uses the listed
  files, then follow :ref:`Uninstall the Software <maintenance-uninstall>`.

Leave the operation locks, game recovery records, and installation state
in place. Use the original command to complete recovery.

.. _trouble-collect:

Collect System Information and Logs
------------------------------------------------------------------------

Run these commands from the project root. The reports are saved locally
under ``validation/local/``.

.. code-block:: bash

   mkdir -p validation/local
   python3 scripts/collect_env.py > validation/local/env.json
   python3 scripts/desktop_preflight.py > validation/local/desktop.json
   python3 hatctl.py status > validation/local/status.json
   sudo journalctl -u lafvin-lcd-hat -b --no-pager > validation/local/service.log

When troubleshooting the desktop, look for the local graphical session in
the report. Review the system and network information before sharing it.
Include the Raspberry Pi model, OS version and whether it is 32-bit or
64-bit, the requested SPI frequency, and steps to reproduce the issue.
