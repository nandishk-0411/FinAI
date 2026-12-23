# Running the document reader on Azure

For the owner. The reader is one small machine, `kycbot-worker`, in the Azure group `kycbot-worker-preview`. It reads files for
the **preview** only. It does not need your laptop.

## Every time: open the tool

1. Open https://shell.azure.com and choose **Bash** if asked (no storage account).
2. Paste, then press Enter:

       git clone -b integration/expo-redesign https://github.com/nandishk-0411/FinAI.git; cd FinAI

Cloud Shell forgets everything when it closes, so step 2 is needed each time. It is free.

## What you want to do

| I want to | Type | What it costs afterwards |
|---|---|---|
| See if it is on and working | `python3 worker/azure/azure_worker.py status` | |
| **Switch it off to save credit** | `python3 worker/azure/azure_worker.py stop` | about $0.21 a day for the disk and address |
| Switch it on again | `python3 worker/azure/azure_worker.py start` | about $1.23 a day |
| Give it the two preview keys again | `python3 worker/azure/azure_worker.py connect` | |
| Move it to the live site (owner, needs approval) | `python3 worker/azure/azure_worker.py connect-production` | same cost; the preview has no reader |
| Move it back to the preview | `python3 worker/azure/azure_worker.py go-back` | |
| Install a newer version of the reader | `python3 worker/azure/azure_worker.py update` | |
| Open a safe line to the machine itself, for repairs only | `python3 worker/azure/azure_worker.py open-ssh`, then `close-ssh` | |
| Remove it for good, after the expo | `python3 worker/azure/azure_worker.py delete` | nothing |

- `stop` **deallocates** the machine. Shutting it down in any other way can keep the full price running.
- After `start`, wait about 3 minutes. The keys are remembered; there is nothing to type.
- While it is off, people can still sign in and upload. Files wait in the queue and are read when it is on again.
- Used 8 hours a day and off otherwise, it costs about $17 a month instead of $37.53.

## Is it healthy?

- `/api/ready` on the preview says `"document_reader": "running"`.
- Manager portal, Overview: **Workers alive** is 1.
- It restarts by itself after a crash or a reboot. If it hangs for 20 minutes, a check on the machine restarts it.

## Protection

- No port is open to the internet, and password login is off. Only your Azure account can control it.
- The two keys are encrypted before they are sent and stay in one file on the machine. Production keys are refused.
- Outside AI is off. The spending limit stays on, so when the credit is used up Azure switches the machine off and charges nothing.
- Check the credit left: Azure portal, search for **Education**.
