# The system underneath the game

How the two processors of the console are set up, what memory is used for,
and which library code the game rests on. Addresses are for the `us` release.
The names are those of `annotations/us/sdk.txt` and its neighbours;
`python3 tools/look.py us NAME` shows the code and the notes that go with it.

## Memory map

| from | to | what |
|---|---|---|
| `01FF8000` | `02000000` | fast instruction memory (ARM9): interrupt entry, matrix maths, inner loops |
| `02000000` | `0216F320` | main module: start-up code, game, library, constant data. Stored packed |
| `0216F320` | `021804C0` | variables of the main module |
| `021804C0` | `021DA300` | overlays, see below |
| `021DA300` | `023E0000` | main heap, 2 MB and a little |
| `023E00DC` | `023FA6E0` | copy of the ARM7's wireless code |
| `027E0000` | `027E4000` | fast data memory (ARM9) |
| `027FF000` | `02800000` | shared by both processors |
| `037F8000` | `03810000` | ARM7 program, its variables, heap and stacks |
| `06000000` | `0601A604` | ARM7 wireless code while it runs, in video memory lent by the ARM9 |

The top of the 4 MB of main memory is reached at `027Fxxxx` through a mirror
of it, so `023E00DC` and the ARM7's `027E00DC` are the same place.

Fast data memory holds, from the bottom: the list of threads to wake after an
interrupt (`027E0000`), the table of interrupt handlers (`027E0008`), a small
heap from `027E00E0` to `027E0B80` (System_Init makes a frame heap of it), the
stack of the main thread (10 KB), the interrupt stack (3 KB).

Useful words in the shared area:

| address | content |
|---|---|
| `027FFC3C` | number of vertical blanks, counted by the ARM7 |
| `027FFC40` | how the program was started; 2 = over download play |
| `027FFC80` | the owner's settings (name, language, touch screen calibration) |
| `027FFDA0`, `027FFDC4` | lower and upper ends of the free part of each arena |
| `027FFDE8` | date and time as read from the clock |
| `027FFE00` | header of the cartridge |
| `027FFF88`, `027FFF8C` | message tags the ARM9 and the ARM7 listen to |
| `027FFF90`, `027FFF94` | microphone |
| `027FFFA8` | X, Y, pen and lid, which only the ARM7 can read |
| `027FFFAA`, `027FFFAC` | touch screen |

## Start of the ARM9

1. `Boot_Start` (`02000800`) turns interrupts off, sets up memory protection
   and caches, sets the three stacks and clears fast data memory, palettes and
   sprites.
2. `Boot_UnpackModule` unpacks the rest of the main module in place. The same
   function unpacks overlays.
3. `Boot_LoadAutoloads` copies the fast memory parts to where they belong. They
   are stored right behind the main module, where its variables will be; these
   are cleared next.
4. `C_InitRuntime` and `Wireless_RunStaticSetup` run set-up code, then `Main`
   (`02003000`) starts as thread with priority 16.
5. `Main_InitProcess` calls `Main_InitHardware`: `OS_Init` (arenas, messages to
   the ARM7, locks, exceptions, threads, reset, both cartridge slots, power),
   then the tick counter and alarms, graphics, the vertical blank handler and
   the file system. It also starts the wireless code on the ARM7, with video
   memory bank D.
6. What is left of main memory becomes the main heap, and `Main_TaskEntry` runs
   as the root task. `Main_InitSystems` creates everything that lives as long
   as the game: fixed heaps, scenes, archives, network, save data, sound.
   `SceneGroup_RunForever` never returns.

## Heaps

There are two kinds. An expandable heap (`ExpHeap_...`) can free single
blocks. A frame heap (`FrameHeap_...`) only grows from both ends and is freed
as a whole or back to a saved state. A negative alignment takes memory from
the far end in both.

`OS_GetInitialArenaLo` and `OS_GetInitialArenaHi` know the free areas. The main
one becomes one expandable heap that takes all of it. `Main_CreateHeaps` cuts a
frame heap of 100 KB (112,640 bytes in a download play game) out of its far end
for the systems that stay. Scenes and tasks take child heaps from the rest.

## Overlays

| overlay | address | loaded by | used for |
|---|---|---|---|
| 0 | `021804C0` | `SceneGroup_Enter` for the Wi-Fi group, `SceneWirelessMenu_Init` in one case | Wi-Fi library and menus |
| 1 | `021804C0` | `SceneGroup_Enter` for the normal group | menu pages for modes and courses, missions, options, nickname, ending |
| 2 | `021804C0` | only in a download play game | 32 bytes of nothing and 320 KB of cleared memory |
| 3 | `021B7B60` | `SceneGroup_RunWifiSetup`, unloaded right after | the Wi-Fi settings program |

Overlays 0 to 2 share one place, so only one of them can be in memory.
`Overlay_SwitchTo` unloads the old one and starts to read the new one in the
background; `Overlay_WaitLoaded` waits, then unpacks it and runs its set-up
functions. Overlay 3 begins where overlay 0 ends and is loaded in one go with
`FS_LoadOverlay`.

Two overlays are also a way to get memory:

- Overlay 2 has no code. A frame heap of 320 KB is made in its cleared part, at
  `021804E0`.
- The variables of overlay 1 are mostly one block of 133,120 bytes at
  `021A9BE0`. When a race starts with overlay 1 loaded, an expandable heap is
  made there (`02059DC8`).

A game that came over download play only starts an overlay if its hash is
right. If not, the overlay is erased and the game stops.

## Interrupts

`OS_IrqHandler` (`01FF8000`) takes the pending interrupt with the lowest
number and jumps through the table at `027E0008`. `OS_IrqReturn` wakes the
threads that the handler named and switches to another thread if needed.
Handlers are set with `OS_SetIrqHandler`; timers and DMA channels go through a
second table.

| interrupt | handler on the ARM9 |
|---|---|
| vertical blank | `020367C4`: calls the hook of the root task, then marks the interrupt as seen for waiting threads |
| timer 0 | `OS_TickIrq`, every 65,536 ticks of 64 clocks |
| timer 1 | `OS_AlarmIrq`, set for the next alarm that is due |
| message from the ARM7 | `PXI_ReceiveIrq` |
| cartridge transfer done | `CARD_RomDmaIrq`, set while a file is read with DMA |
| 3D command queue runs low | `DMA_FifoIrq`, set while a display list is sent |

## Threads of the ARM9

A lower number wins. The worker thread has priority 17, just below the main
thread (16), so it only runs when the main thread waits; the cartridge thread
has 4. The idle thread has 31 and halts the processor.

## Messages between the processors

One word: 5 bits tag, 1 bit error, 26 bits data. `PXI_Send` sends it, the
function set with `PXI_SetCallback` gets it.

| tag | for |
|---|---|
| 4 | settings memory |
| 5 | clock |
| 6 | touch screen |
| 7 | sound |
| 8 | power: screens, lights, sleep |
| 9 | microphone |
| 10 | wireless |
| 11 | save memory and ROM |
| 12 | reset |
| 13 | slot 2 |
| 14 | game card was pulled out |
| 15 | lending video memory for the wireless code |

## The ARM7 side

The ARM7 program holds no game code. It is loaded to `02380000`. Its start-up
code copies the main part to `037F8000` and goes to `Main` (`037F846C`), which
puts the wireless code aside, sets up the system, sound and
the drivers, and then sleeps in a loop that only looks for a reset and for
cartridges that were pulled out. All work is done in threads and interrupts:

| thread | priority | does |
|---|---|---|
| `SND_ThreadMain` | 6 | sequences and voices, woken by an alarm |
| `SPI_ThreadMain` | 2 | touch screen, settings memory, microphone, power |
| `RTC_ThreadMain` | 12 | clock |
| `CARD_ThreadMain` | 15 | save memory |
| `WM_RequestThreadMain` | | wireless requests from the ARM9, through `wm_request_table` |

The vertical blank handler counts the frames and blinks the power light.

### Sound commands

The ARM9 never touches the sound hardware. It collects commands (`SND_Cmd...`)
and sends them as a list with `SND_FlushCommands`; `SND_ProcessCommands` on the
ARM7 carries them out.

| number | command |
|---|---|
| 0-3 | start a sequence, stop, prepare, start the prepared one |
| 4, 5 | pause, skip ahead |
| 6, 7 | change a value of a player, of some tracks |
| 8, 9 | mute tracks, choose the channels tracks may use |
| 10, 11 | set a variable of a player, a global variable |
| 12, 13 | start and stop channels, capture and alarms together |
| 14-16 | set up a channel: sample, square wave, noise |
| 17, 18 | set up capture, an alarm |
| 19-21 | timer, volume, pan of several channels |
| 22-25 | surround, master volume, master pan, output routing |
| 26-28 | reserve channels, give them back, stop all others |
| 29 | address of the shared status block |
| 30-32 | a sequence, bank or wave is about to be removed: stop what uses it |
| 33 | copy the driver's state for the ARM9 |

What the game plays with them is in [sound.md](sound.md).
