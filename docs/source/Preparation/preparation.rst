.. _system-preparation:
.. _preparation-guide:

Prepare the Raspberry Pi
========================

This section prepares the Raspberry Pi and establishes the first login. The
project software is not installed yet. For a first-time setup, complete the
steps in this order:

1. Use Raspberry Pi Imager to write Raspberry Pi OS to the microSD card and
   configure the network and SSH in advance.
2. Install the LAFVIN 2.0 inch LCD HAT while the Raspberry Pi is completely
   powered off.
3. Start the Raspberry Pi for the first time and log in through SSH or a local
   desktop terminal.

.. warning::
   Power off the Raspberry Pi and disconnect its power supply before attaching
   or removing the HAT.

After completing this section, you should be able to log in to the Raspberry
Pi from a terminal and access the internet.

.. toctree::
   :maxdepth: 2

   1.flash_raspberry_pi_os
   2.install_hat
   3.first_boot_and_login
