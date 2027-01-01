# FDs, Sockets & epoll — everything is a file descriptor, and an event loop is just `epoll_wait` inside a while-loop

**Level 8 · The Kernel · Session 5 · [INTERVIEW-CRITICAL]**

## In plain words

When your program opens a file, a network connection or a pipe, the operating system doesn't hand you the thing itself. It hands you a small number, like a cloakroom ticket, and keeps the real object on its side of the counter. Every read, write and close goes through that ticket number. Because files, sockets and pipes all look the same from your side, one thread can watch thousands of connections at once by asking the operating system a single question: "which of my tickets have something ready for me?" That question, asked over and over in a loop, is what an event loop is. asyncio, uvicorn, nginx, Redis and Node are all built on it.

## Why it matters: the problem

Say you run a FastAPI service that streams LangGraph agent output to 10,000 browsers over WebSockets. At any moment, maybe 50 of them are actually receiving tokens. The rest are idle, waiting for the agent to think.

If you give each connection its own thread doing a blocking `read()`, you have 10,000 threads, most of them parked, each holding a stack and a kernel object, and each wake-up costs a context switch. That burns memory and switching overhead for sockets that are silent 99% of the time. What you want instead is one thread that sleeps until *any* connection has data, wakes up, handles exactly those, and sleeps again. That's the epoll pattern.

The same ideas explain the 3 a.m. pages. File descriptors are a **finite resource**, capped by `ulimit -n`. "Too many open files" is either a leak or a limit you never raised, and it always seems to happen at 3 a.m. And when a server "accepts connections but responses stall," the answer usually lives in a kernel queue or buffer, not in your Python code. You'll use this every time you reason about uvicorn workers, asyncio, connection pools or load testing.

## How it works

Let's follow one HTTP request against a single-threaded epoll server, one system call at a time. A system call, or syscall, is your program asking the kernel to do something.

**Setup.** The server calls `socket()` and gets back file descriptor 3. A file descriptor, or FD, is just an integer index into your process's FD table, which points at a kernel object. It calls `bind(3, :8000)` and `listen(3, backlog=511)`. The backlog sizes the **accept queue**, which holds connections whose handshake is finished and that are waiting for you to `accept()` them. Then `epoll_create1()` returns FD 4. Yes, the epoll instance is itself a file descriptor. Finally `epoll_ctl(4, ADD, 3, EPOLLIN)` registers interest: "tell me when the listen socket is readable."

**The loop blocks.** The thread calls `epoll_wait(4)` and goes to sleep. It's taken off the runqueue entirely, so it costs nothing while it waits. The scheduling side of that is in [processes_threads_scheduling.md](processes_threads_scheduling.md).

**A client connects.** The kernel does the TCP handshake *by itself*. When the SYN arrives, the half-open connection goes into the SYN queue. When the final ACK arrives, it moves to the accept queue. Only now is FD 3 "readable," and `epoll_wait` returns. Notice what "readable" means on a listen socket: *a connection is ready to accept*. If the accept queue overflows because the server is slow, new connections get dropped or the kernel retries its SYN-ACK. That's overload showing up *before your code even runs*.

**Accept.** `accept(3)` returns **FD 5**, the connected socket for this one client. You set it non-blocking with `O_NONBLOCK` and register it with `epoll_ctl(4, ADD, 5, EPOLLIN)`.

**Request bytes arrive.** They sit in FD 5's kernel **receive buffer**. epoll puts FD 5 on its ready list, and `epoll_wait` returns it. Now `read(5)` copies bytes from the kernel buffer into yours *without blocking*, because the data was already there. That's the whole trick of readiness-based I/O: **you only ever read when reading is free**.

**You write the response.** `write(5)` copies into the kernel **send buffer** and returns. Delivering it is now the kernel's problem. If the client is slow and the send buffer fills up, a blocking write would stall, and a non-blocking write returns `EAGAIN`, which means "try again later." At that point you register for `EPOLLOUT` and wait until the socket is writable. This is backpressure at the socket level.

**Close.** `close(5)` decrements the kernel object's reference count and frees the number 5 for reuse. Forget to do this on an error path and you leak one FD per failed request. Watching `ls /proc/<pid>/fd | wc -l` climb is the smoking gun.

*Pause here: the client connected, but your code hasn't called accept yet. Has the TCP handshake happened?*

Yes. The kernel finished it before you ever saw the connection. `accept` only takes the finished result off the queue. That matters under overload: if the accept queue fills, the *kernel* starts refusing or dropping handshakes, so users see connection errors even though your code never got a chance to shed load gracefully.

## The mental model

Think of a busy restaurant with one very efficient waiter.

The coat-check tickets are file descriptors: small numbers that stand for something the house is holding for you. The front door with a host is the listening socket, and the line of seated-but-not-yet-greeted parties is the accept queue. The host seats people without the waiter's involvement, which is the kernel doing the handshake on its own. Each table is a connected socket, and the order slip waiting on the table is the receive buffer. The waiter is your single thread. Instead of standing at one table waiting for them to decide, which is a blocking read, the waiter stands at the kitchen pass and looks at a light board. A table's light comes on when it's ready to order. That board is epoll's ready list, and glancing at it is `epoll_wait`. The waiter only walks to tables whose light is on, so every trip is useful. Sending food out to a table is writing into the send buffer. If a table is still eating and has no room for the next course, the food waits at the pass, and that's backpressure.

The older `select` and `poll` are like a waiter who walks past every single table each time and asks "ready yet?" That's fine with ten tables and hopeless with ten thousand.

The analogy breaks in two places. A real waiter can be interrupted; an event loop thread can't. If the waiter stops to cook one dish personally, which is a blocking callback, every other table waits. And regular disk files don't fit the light-board model at all, because epoll always reports them as "ready," which is why disk I/O needs a different approach.

The diagram below shows two zones. In your process there's the FD table, with 0, 1 and 2 for standard input, output and error, 3 for the listen socket, 4 for the epoll instance, and 5, 6, 7 and onward for client sockets. Next to it is the event loop, which calls `epoll_wait` and dispatches ready descriptors. In the kernel there's the listen socket with its SYN queue and accept queue, two client sockets each with a receive buffer, and the epoll instance with its interest list and ready list. The FD table entries point at these kernel objects. Packets arrive from the network card into client socket 5. Once data is buffered, FD 5 is added to epoll's ready list. `epoll_wait` returns the list containing 5 to the loop, and the loop calls `read(5)`, which drains the buffer with no waiting.

```mermaid
flowchart LR
    subgraph proc ["Your process"]
        FDT["FD table\n0:stdin 1:stdout 2:stderr\n3:listen sock 4:epoll\n5,6,7…: client socks"]
        LOOP["event loop:\nwhile True:\n  epoll_wait()\n  dispatch(ready fds)"]
    end
    subgraph kernel ["Kernel"]
        LS["listen socket\nSYN queue → accept queue"]
        CS5["client sock 5\nrecv buffer"]
        CS6["client sock 6\nrecv buffer"]
        EP["epoll instance\ninterest list + ready list"]
    end
    FDT --> LS & CS5 & CS6 & EP
    NIC["NIC: packets arrive"] --> CS5
    CS5 -- "data buffered →\nfd 5 added to ready list" --> EP
    EP -- "epoll_wait returns [5]" --> LOOP
    LOOP -- "read(5) drains buffer\n(no waiting — it's ready)" --> CS5
```

## The types, from simple to deep

**File descriptors, the basic unit.** An FD is an integer index into your process's FD table, pointing at a kernel object: a file, a socket, a pipe, a timer, and so on. One API, `read`, `write` and `close`, works over all of them. That uniformity is what makes event loops possible. Every process starts with 0, 1 and 2 already open.

**Listening sockets versus connected sockets.** These are **different objects**, and confusing them is a common interview slip. The listening socket never carries request data. `accept()` pops a completed connection off its accept queue and hands you a *new* FD for each client. "Readable" on a listening socket means a connection is waiting in the accept queue, so `accept` won't block. "Readable" on a connected socket means bytes are waiting in the receive buffer, so `read` won't block.

**Blocking versus non-blocking.** A blocking `read()` on a socket with no data parks your whole thread. Mark the FD non-blocking with `O_NONBLOCK`, and the same call returns `EAGAIN` instead. Non-blocking on its own just turns waiting into busy-polling. It becomes useful when you pair it with a way to ask the kernel "which of these are ready?"

**`select`.** The oldest way to ask. You pass a fixed-size bitmap of FDs into the kernel on every call, the kernel scans all of them, and you rebuild the set every time. It's capped at 1024 file descriptors, and costs order n per call, meaning the work grows with the number of descriptors you're watching.

**`poll`.** Removes the 1024 cap by taking an array instead of a bitmap, but you still submit the entire array on every call and the kernel still scans it all. Still order n per call.

**`epoll`.** Linux's answer. You register each FD once with `epoll_ctl`, and the interest list lives *in the kernel* across calls. When data arrives, the kernel pushes that FD onto a ready list, and `epoll_wait` just hands you that list. The cost is proportional to the number of ready descriptors, not registered ones. At 10,000 connections where 50 are active, that's the whole ballgame. The macOS and BSD equivalent is `kqueue`, and Python's `selectors` module picks the right one for your platform. Be honest about when it doesn't matter: below roughly 100 descriptors, the difference is noise.

*Pause here: why is epoll proportional to ready descriptors while poll is proportional to registered ones?*

Because epoll's interest list persists in the kernel, and arriving data pushes the descriptor onto a ready list as a side effect. `epoll_wait` just takes that list. `poll` re-submits and re-scans the whole array on every single call.

**The event loop.** An event loop is literally `while True: events = epoll_wait(); dispatch(events)`. One thread that never blocks except inside `epoll_wait`. asyncio, uvicorn, nginx, Redis and Node all have this exact shape, and [asyncio_event_loop.md](../concurrency/asyncio_event_loop.md) builds directly on this doc. The consequence is the rule every asyncio developer learns the hard way: any callback that blocks freezes everything.

**Level-triggered versus edge-triggered.** These are two epoll modes. Level-triggered, the default, keeps reporting "FD 5 is readable" for as long as data remains in the buffer. It's forgiving: if you only read half, you'll be told again. Edge-triggered fires once per *new* arrival of data. You must drain the socket until you get `EAGAIN`, or you'll lose the wake-up and the connection will hang. nginx uses edge-triggered, asyncio uses level-triggered, and you should use level-triggered unless benchmarks tell you otherwise.

**FD limits and leaks.** Descriptors are capped per process by `ulimit -n`. Container images can default to a soft limit of 1024. When you hit the cap, the next `accept()`, `open()` or `socket()` fails with `EMFILE`, "Too many open files." Existing connections keep working while new ones are rejected, which makes it confusing to diagnose. The usual bug is a socket or file not closed on an error path, which a `finally` block or a context manager would have prevented.

**Kernel queues versus app queues, and backpressure.** Two different queues can fill under load. The accept queue in the kernel holds finished handshakes; if it overflows, the kernel drops new connections. Your application's own queue holds accepted requests waiting for a worker. Separately, each socket's send buffer can fill when clients read slowly, which is where `EPOLLOUT` backpressure comes in. Naming kernel-side queues separately from app-side queues is the senior move.

**Where the model breaks: disk files and io_uring.** epoll is readiness-based, and regular *files* are always "ready." Readiness is meaningless for them, because a disk read can still take milliseconds after you start it. That's why asyncio can't do true async disk I/O and hands file work to a thread pool instead, and why `io_uring` exists. io_uring is completion-based: you submit the operation, and the kernel tells you when it's *done*, not when it's *ready to start*. Know the name; don't claim production experience you don't have.

Imagine it's 2 a.m. and your service starts returning connection errors to new users, while existing WebSocket sessions keep working fine. CPU is at 20%, memory is fine. You check `ls /proc/<pid>/fd | wc -l`: 4,090, and `ulimit -n` is 4,096. Some error path in your upstream client isn't closing its socket. Every failed upstream call has been leaking one descriptor for days. An FD leak is the only leak that takes down a service with healthy CPU and healthy memory.

## Opinions worth having

**Event loops are for many mostly-idle connections.** That's the 10,000-WebSocket case, where per-connection threads would burn memory and context switches for sockets that are 99% silent. For 40 concurrent busy requests, a threadpool is simpler and just as fast. Don't cargo-cult the loop.

**Raise `ulimit -n` deliberately in production** and alert on FD count per process. Container images often default to a soft limit of 1024. An FD leak is the only leak that takes down a healthy-CPU, healthy-memory service.

**Backlog and accept-queue overflow are real tuning knobs, but they're the symptom dial.** If the accept queue overflows, the fix is capacity or load shedding, covered in `system-design/requests/backpressure_load_shedding.md`, not a bigger queue.

**Know where the model breaks.** epoll is readiness-based, and regular files are always "ready." That's why asyncio can't do true async disk I/O and why `io_uring`, which is completion-based, exists. Know the name, but don't claim production experience you don't have.

## Interview questions

**"What happens, at the syscall level, when a request hits your API?"**
Walk it through: the kernel does the handshake, the connection lands in the accept queue, `accept` gives you a new FD, epoll reports it readable, you do a non-blocking read, and your write goes into the send buffer. Distinguishing the listening socket from the connected socket earns senior credit.

**"What is an event loop, really?"**
It's `while True: ready = epoll_wait(); run the callbacks for the ready descriptors`. A single thread that never blocks except in `epoll_wait`. So any callback that blocks freezes everything, which is exactly the setup for the asyncio session.

**"select versus poll versus epoll?"**
select uses a fixed 1024-entry bitmap, scans all of it, and rebuilds the set every call. poll removes the 1024 cap but still scans everything every call. epoll keeps a stateful interest list in the kernel, so wake-ups cost in proportion to the ready descriptors, and it adds edge- and level-triggered modes. Then say when it *doesn't* matter: below roughly 100 descriptors.

**"The server accepts connections but responses stall under load. Where do you look?"**
Look for full send buffers from slow clients with no backpressure. Separate the accept queue from the app's queue. Check for FD exhaustion. And look for one blocking callback stalling the loop. Naming kernel-side queues separately from app-side queues is the senior move.

**"Why can't epoll make disk reads async?"**
Files are always readable in epoll's model, so readiness means nothing for them. The answers are thread pools, which is what asyncio does for files, or io_uring's completion model.

## Practice rep

Time box: 60 minutes, pass or fail. Build `echo_server.py`, about 30 lines, using only the standard library `selectors` module, with no asyncio. It runs on a single thread with a non-blocking listen socket and echoes every line back to any number of concurrent clients.

1. Verify it with two simultaneous `nc localhost 8000` sessions, typing interleaved lines.
2. In a Linux container, run it under `strace -f -e trace=network,epoll_ctl,epoll_wait,read,write,close python echo_server.py`, connect, send one line, and disconnect.
3. In comments at the bottom of the file, paste the strace excerpt and annotate **every** syscall from connect to close with one phrase each.
4. Kill a client mid-session. Confirm the server survives and the FD count, from `ls /proc/<pid>/fd`, returns to baseline.

**Pass:** both `nc` clients echo correctly and simultaneously on one thread. Every syscall in the trace is annotated correctly, and the words accept queue and receive buffer appear in your annotations. The FD count provably returns to baseline after disconnects.

**Fail:** you used asyncio or threads, any syscall is unexplained, or FDs never return to baseline.

## Self-check

Five questions, answers at the bottom.

1. What does "readable" mean on a listening socket, and what does it mean on a connected socket?
2. Your process shows 4,090 FDs and `ulimit -n` is 4,096. What breaks first, and what's the likely bug class?
3. Why does `write()` usually return instantly even though the client is on a slow network, and when does it stop returning instantly?
4. Why is epoll proportional to ready descriptors while poll is proportional to registered ones?
5. Where did the TCP handshake happen relative to your `accept()` call, and why does that matter under overload?

---

<details><summary>Answers</summary>

1. On a listening socket, it means a completed connection is sitting in the accept queue, so `accept` won't block. On a connected socket, it means bytes are sitting in the receive buffer, so `read` won't block.
2. The next `accept()`, `open()` or `socket()` fails with `EMFILE`, "Too many open files." New connections are rejected while existing ones keep working. The bug class is an FD leak on an error path: a socket or file not closed in a `finally` block or context manager.
3. `write` copies into the kernel send buffer and returns, and the kernel drains it at the client's pace. It stops being instant when the buffer fills because the client is slow. A blocking write then stalls, a non-blocking one returns `EAGAIN`, and you need `EPOLLOUT`-based backpressure.
4. epoll's interest list lives in the kernel across calls. Arriving data pushes the descriptor onto a ready list, and `epoll_wait` just hands over that list. poll re-submits and re-scans the entire descriptor array on every call.
5. The kernel completed it before you ever saw the connection; `accept` only dequeues the result. Under overload, the accept queue fills and the *kernel* starts refusing or dropping handshakes, so users see connection errors even though your code never got a chance to shed load.

</details>
