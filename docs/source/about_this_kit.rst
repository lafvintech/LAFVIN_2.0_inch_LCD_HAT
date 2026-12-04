.. _about-this-kit:

About the Kit
========================================================================

The LAFVIN 2.0 inch LCD HAT plugs into the 40-pin GPIO header on a Raspberry
Pi. It has a 2.0-inch LCD, a five-way joystick, four buttons labeled A through
D, a top button, and an RGB indicator. With the project software installed,
the HAT displays the Raspberry Pi desktop and lets you control the mouse
with the joystick and buttons.

.. figure:: /img/product/front.jpg
   :alt: Front view of the LCD HAT showing the display, joystick, and buttons A through D
   :width: 700px

Hardware and Features
------------------------------------------------------------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72
   :class: kit-overview-table

   * - Feature
     - Description
   * - LCD
     - 2.0-inch LCD with an ST7789P3 controller and a native resolution of
       240 × 320 pixels. The software rotates the display to 320 × 240
       landscape by default.
   * - Display interface
     - Write-only 4-wire SPI on SPI0, using CE0.
   * - Joystick
     - Five digital inputs for up, down, left, right, and center press.
   * - Buttons
     - A, B, C, D, and the top button.
   * - RGB indicator
     - Common-anode RGB LED with active-low channels.
   * - Connection
     - Plugs directly into the Raspberry Pi's 40-pin GPIO header without
       additional wiring.

The LCD does not support touch input. The software provides joystick mouse
control, RGB feedback for inputs, switching between HAT and normal display
modes, a Snake game, and a button and RGB programming example. See the
:ref:`GPIO reference <gpio-reference>` for pin assignments and logic levels.

.. _kit-contents:
.. _kit-accessories:

Kit Contents and What You Need
------------------------------------------------------------------------

The kit includes one LCD HAT, mounting screws, and brass standoffs. You will
need a Raspberry Pi, a compatible power supply, and a storage card for the
operating system. The first installation requires an internet connection.
Use a computer and card reader to write the operating system to the card.

An HDMI monitor, USB keyboard, and USB mouse are optional for initial setup.
Once SSH is configured, you can use another computer to access the Raspberry
Pi. See the :ref:`Quick Start <quick-start>` for installation steps.

.. figure:: /img/product/pack.jpg
   :alt: LCD HAT, brass standoffs, screws, and screwdriver included in the kit

.. _kit-support-matrix:
.. _compatibility:

System Requirements
------------------------------------------------------------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72
   :class: kit-overview-table

   * - Item
     - Requirement
   * - Raspberry Pi
     - Raspberry Pi Zero 2 W, Pi 3B+, Pi 4B, or Pi 5.
   * - Operating system
     - Raspberry Pi OS Bookworm or Trixie. The 64-bit desktop edition is
       recommended.
   * - Desktop environment
     - labwc on Wayland, with the existing kanshi startup configuration.
   * - Network and user account
     - Access to the operating system's package repositories. Run the
       installer from the account you use to sign in to the desktop. This
       account must have ``sudo`` access.

The pre-installation check verifies the boot layout, KMS,
``auto_initramfs=1``, and the required kernel modules. Custom kernels, other
desktop environments, and X11 setups require separate evaluation.

Users have reported basic functionality on all four Raspberry Pi models
listed above.

.. warning::

   Shut down the Raspberry Pi and disconnect its power supply before
   attaching or removing the HAT. Check the orientation and alignment of the
   40-pin GPIO connector before attaching the HAT.

When you are ready to install the software, follow the
:ref:`Quick Start <quick-start>`.
