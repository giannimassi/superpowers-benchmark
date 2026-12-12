# Inherit DNS servers from a base VM template

A base template specifies a list of resolver addresses under `dns`. A derived template refers to that template in its `base` list and leaves `dns` unset. The resulting configuration drops the base template's resolver addresses.

Keep the base template's DNS server list when the derived template does not supply its own.
