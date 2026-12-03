# CS4065 Project 2: Bulletin Board Deliverables Checklist

## Preamble: General Project Requirements

### Technical constraints

- [x] Implement a client and a standalone server, using Java, Python, and/or C/C++
- [x] Use only raw sockets for networking, with no other built-in or third-party networking libraries
- [x] Use unicast sockets only (the server tracks all connected client sockets)
- [ ] ~~_(Optional, about +5%)_ Write the client and server in different languages~~
- [x] _(Optional, up to +5%)_ Build a GUI client
- [x] Submit one common codebase in which Parts 1 and 2 work together in the same process run. Users must be able to switch between the two parts without disconnecting from the server.

### Protocol and server architecture

- [x] Design and document a client-server protocol (plain text, XML, or JSON) with a format both sides can parse
- [x] Use one thread per TCP connection (similar to the Project 1 multithreaded web server)
- [x] Keep each TCP connection open until the client leaves the group and disconnects from the server
- [x] Listen on a non-system port (above 1023)

### Documentation (15%)

- [x] Comment the code and use expressive variable names
- [x] Write a README with:
  - [x] Names of all group members at the very top
  - [x] Compile and run instructions for the server and client, including any required software or packages
  - [x] Usability instructions, only where they differ from the suggested commands
  - [x] A description of major issues encountered and how they were handled, or why they weren't

## Part 1: Public Message Board (40% of functionality)

### Server

- [x] Run as a standalone process that listens endlessly on a fixed port
- [x] Treat all clients as members of one public group
- [x] Prompt each joining client for a user name and reject names already in use (no authentication required)
- [x] Track users as they join and leave the group
- [x] Notify all other connected clients when a user joins
- [x] Notify all other connected clients when a user leaves
- [x] When a user joins, send them the list of users already in the group
- [x] When a user joins, send them only the last 2 messages posted before they joined
- [x] When a user posts, deliver the message to the other users in the group
- [x] Store messages with a unique ID, sender, post date, subject, and content
- [x] Display each message in the format `Message ID, Sender, Post Date, Subject` (content not included)
- [x] On request, return the full content of a message given its ID

### Client

- [x] `%connect <address> <port>`: connect to a running server
- [x] `%join`: join the public board
- [x] `%post <subject> <content>`: post a message
- [x] `%users`: list users in the group
- [x] `%message <id>`: retrieve a message's content
- [x] `%leave`: leave the group
- [x] `%exit`: disconnect from the server and quit the client
- [x] Display incoming notifications and posts from other users as they arrive
- [x] Handle invalid input and errors gracefully (bad ID, duplicate name, not connected, and so on)

## Part 2: Multiple Private Message Boards (30% of functionality)

### Server

- [x] After a client connects, provide a list of 5 predefined groups
- [x] Let users select a group by ID or by name
- [x] Let a user be a member of multiple groups at the same time
- [x] Keep users, messages, and notifications isolated per group (members of one group can't see another group's users or messages)
- [x] Apply the Part 1 behaviors per group: join and leave notifications, user list on join, last 2 messages on join, post delivery, and message retrieval by ID
- [x] Keep a separate message board and message ID space for each group (or document an alternative design)

### Client

- [x] `%groups`: list all joinable groups
- [x] `%groupjoin <id|name>`: join a group
- [x] `%grouppost <id|name> <subject> <content>`: post to a specific group's board
- [x] `%groupusers <id|name>`: list users in a group
- [x] `%groupleave <id|name>`: leave a specific group
- [x] `%groupmessage <id|name> <message-id>`: retrieve a message from a specific group's board
- [x] Make notifications and posts show which group they belong to
- [x] Handle invalid input (unknown group, not a member, and so on)

## Grading Map (50 points)

| Category      | Weight                       | Covered by                                 |
| ------------- | ---------------------------- | ------------------------------------------ |
| Functionality | 70% (40% Part 1, 30% Part 2) | Part 1 and Part 2 sections                 |
| Usability     | 15%                          | Command sets, error handling, optional GUI |
| Documentation | 15%                          | Preamble: code comments, README, Makefile  |
