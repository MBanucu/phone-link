# Secret options: the SOCKS credentials and the phone PIN.  The values never
# enter the store; they stay in the root-only environment file named here.
{ lib, ... }:
{
  options.phoneLink = {
    proxyUser = lib.mkOption {
      type = lib.types.str;
      default = "proxy";
      description = "Username for the phone's SOCKS proxy.";
    };

    secretsFile = lib.mkOption {
      type = lib.types.str;
      default = "/etc/nixos/phone-socks-secrets";
      description = ''
        Environment file providing PHONE_SOCKS_PASS and PHONE_PIN (and
        PHONE_AP_PASS with the declarative AP).  Keep it outside the Nix store,
        readable by root only.
      '';
    };
  };
}
