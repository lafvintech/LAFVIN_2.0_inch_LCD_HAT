.. _gpio-reference:

GPIO and Configuration
========================================================================

Use this page when developing or troubleshooting. For everyday use, plug
the HAT directly into the 40-pin GPIO header.

GPIO Pinout
------------------------------------------------------------------------

The table lists both **BCM GPIO numbers** and **physical numbers on the
40-pin header**. The board configuration is in ``config/board.json`` in the
source directory and in ``/etc/lb020/board.json`` after installation.

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Function
     - BCM GPIO
     - Physical pin
   * - LCD MOSI
     - 10
     - 19
   * - LCD SCLK
     - 11
     - 23
   * - LCD CS
     - 8
     - 24
   * - LCD DC
     - 25
     - 22
   * - LCD RESET
     - 27
     - 13
   * - LCD backlight
     - 24
     - 18
   * - A
     - 21
     - 40
   * - B
     - 20
     - 38
   * - C
     - 16
     - 36
   * - D
     - 17
     - 11
   * - Top button
     - 22
     - 15
   * - Joystick (up / down / left / right / center)
     - 5 / 19 / 6 / 26 / 13
     - 29 / 35 / 31 / 37 / 33
   * - RGB (red / green / blue)
     - 23 / 12 / 18
     - 16 / 32 / 12

The buttons and joystick use pull-up inputs that go low when pressed. The
RGB LED is common-anode, with active-low color channels. The LCD backlight
is active-high. CS and RESET are active-low, and DC is 0 for commands and 1
for data. The software detects the GPIO controller and its gpiochip number
automatically.

Keep the LCD control pins reserved for the display driver while it is
running. To customize button and RGB behavior, follow the
:ref:`Buttons and RGB Example <development>`, including the step to stop
the HAT service. The GPIO assignments correspond to the board's wiring.

.. _parameters-runtime:
.. _runtime-fields:

Runtime Settings
------------------------------------------------------------------------

Run ``sudo nano /etc/lb020/runtime.json`` to edit the existing fields and
keep the file in valid JSON format. After saving, release the joystick and
mouse buttons, then run ``sudo systemctl restart lafvin-lcd-hat``. The table
shows the defaults for a new installation. Updates keep your custom settings.

.. list-table::
   :header-rows: 1
   :widths: 42 18 40
   :class: kit-overview-table

   * - Field
     - Default
     - Description
   * - ``mouse_enabled``
     - ``true``
     - Set to ``false`` to disable joystick mouse control.
   * - ``rgb_mode``
     - ``"activity"``
     - Input feedback. Set to ``"off"`` to turn the indicator off, or
       ``"cycle"`` to cycle through colors.
   * - ``speed``
     - 100
     - Base mouse speed.
   * - ``acceleration_enabled``
     - ``true``
     - Speeds up the pointer when you hold the joystick in one direction.
       Releasing the joystick or changing direction restores the base speed.

Other Fields
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

* **Polling and debounce.** ``poll_ms`` sets the input polling interval.
  It defaults to 5 ms and accepts 1–50 ms. ``debounce_ms`` sets the
  debounce time. It defaults to 20 ms and accepts 0–200 ms.
* **Acceleration.** ``acceleration_delay_seconds`` sets the delay before
  acceleration and defaults to 0.35 seconds. ``acceleration_ramp_seconds``
  sets the time to reach maximum speed and defaults to 0.85 seconds.
  ``acceleration_max_multiplier`` defaults to 3 times the base speed.
* **Configuration version and exit button.** Keep ``schema_version`` set to
  ``1``. If pressing D stops the HAT service, restore ``exit_button`` in the
  older configuration to its default value of ``null``.

.. _spi-frequency:

Requested SPI Frequency
------------------------------------------------------------------------

A new installation requests 24 MHz by default. You can choose 8, 16, or
24 MHz. These settings specify the requested rate, and the actual clock rate
has yet to be measured. To lower the frequency, see
:ref:`LCD Flickers or Stops Updating <lcd-flicker>`.
