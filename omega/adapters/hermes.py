"""Hermes is a client, never a second task owner."""
from omega.config import ROOT
def interface():
    return {'launcher':str(ROOT/'omega.cmd'),'state_owner':'Omega Core','read_commands':['status','tasks','inspect','capabilities','queue','agents','skills','map'],
            'input':'literal general requests only','activation':'existing profiles unchanged'}
