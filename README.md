# CS4065 Programming Assignment 2: Bulletin Board

Group members: Colin Davis, Huy Le, Caden Burks-D'amico

## Protocol:

Messages exchanged between the client and server will use a plaintext format.

Each "packet" will begin with the command the client wants to send. From this, the server will expect the remainder of the packet to include the fields that relate to that particular command.

Different fields within a packet will be separated with a single newline character.

The end of a packet will be represented with two subsequent newline characters.

## Running the server and test client

The project requires Python 3. No third-party packages are needed; the GUI uses
Python's standard-library Tkinter module.

Open two terminals from the project directory. In the first terminal, start the
server:

```text
cd src
python server.py
```

In the second terminal, start the standalone four-tab test client:

```text
cd src
python gui_client.py
```

In the **Connect / Join** tab, connect to `127.0.0.1` on port `3001` and join
with a username. The other tabs let you post a message, list users, and select
or enter a message ID to retrieve its full content. The server can also be
started on another port with `python server.py --port <port>`.

Alternatively, a pure CLI client can be used:
```
cd src
python client.py
```

## Commands:
- [x] `%connect <address> <port>`: connect to a running server
- [x] `%join`: join the public board
- [x] `%post <subject> <content>`: post a message
- [x] `%users`: list users in the group
- [x] `%message <id>`: retrieve a message's content
- [x] `%leave`: leave the group
- [x] `%exit`: disconnect from the server and quit the client
- [x] `%groups`: list all joinable groups
- [x] `%groupjoin <id|name>`: join a group
- [x] `%grouppost <id|name> <subject> <content>`: post to a specific group's board
- [x] `%groupusers <id|name>`: list users in a group
- [x] `%groupleave <id|name>`: leave a specific group
- [x] `%groupmessage <id|name> <message-id>`: retrieve a message from a specific group's board

## Notable Implementation Differences

For simplicity, a few items have deviated slightly from the exact wording provided for the project. They are documented here.

- The `%join` command accepts the username as an argument instead of the server and client sending additional, unnecessary packets back and forth to obtain a username

- The assignment reads as though the server should not "echo back" messages to the client that sent it and only broadcast it to everyone else. This makes it impossible for the client sending the message to display the proper message format with the message id since it will never receive one. Instead, the server will broadcast the successfully received message to everyone in the group

No major issues worthy of documentation were encountered in the process of building this project
