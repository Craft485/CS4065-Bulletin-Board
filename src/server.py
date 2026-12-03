import socket, threading, argparse


from datetime import datetime
from protocol import build_packet, read_packet

users = {}
messages = []
next_message_id = 1
lock = threading.Lock()

# Each private board owns its users, messages, and ID counter.
private_boards = {}
board_aliases = {}
for number in range(1, 6):
  board_id = f"group{number}"
  board_name = f"Private Board {number}"
  private_boards[board_id] = {
    "name": board_name,
    "users": {},
    "messages": [],
    "next_message_id": 1,
  }
  board_aliases[str(number)] = board_id
  board_aliases[board_id] = board_id
  board_aliases[board_name.lower()] = board_id

# Private-board commands (both accepted spellings) mapped to the action they perform,
# the minimum number of fields they need, and the client usage text. Used to send
# specific error messages when a command is sent before %join or with missing fields.
GROUP_COMMANDS = {}
for command_names, action, min_fields, usage in (
  (("GROUP_JOIN", "GROUPJOIN"), "join a group", 1, "%groupjoin <id|name>"),
  (("GROUP_POST", "GROUPPOST"), "post to a group", 3, "%grouppost <id|name> <subject> <content>"),
  (("GROUP_USERS", "GROUPUSERS"), "list a group's users", 1, "%groupusers <id|name>"),
  (("GROUP_LEAVE", "GROUPLEAVE"), "leave a group", 1, "%groupleave <id|name>"),
  (("GROUP_MESSAGE", "GROUPMESSAGE"), "read a group's messages", 2,
    "%groupmessage <id|name> <message-id>"),
):
  for command_name in command_names:
    GROUP_COMMANDS[command_name] = (action, min_fields, usage)


def send_packet(client_socket, command, *fields):
  """Send one protocol packet to a client socket, ignoring errors from closed connections."""
  try:
    client_socket.sendall(build_packet(command, *fields).encode())
  except OSError:
    pass


def broadcast(command, *fields, exclude=None):
  """Send a packet to every user on the public board, optionally skipping one socket."""
  with lock:
    clients = [client for client in users.values() if client is not exclude]
  for client in clients:
    send_packet(client, command, *fields)


def send_group_list(client_socket):
  # Send one GROUP_LIST packet (board ID, board name) for each predefined private board.
  # Used by the GROUPS command and automatically right after a client joins.
  for board_id, board in private_boards.items():
    send_packet(client_socket, "GROUP_LIST", board_id, board["name"])


def resolve_board(value):
  """Map a group number, ID or name (any case) to its board ID, or None if unknown."""
  if not value:
    return None
  return board_aliases.get(value.lower())


def broadcast_board(board, command, *fields, exclude=None):
  """Send a packet to every member of one private board, optionally skipping one socket."""
  with lock:
    clients = list(board["users"].values())
  for client in clients:
    if client is not exclude:
      send_packet(client, command, *fields)

def handle_client_connection(client_socket: socket.socket):
  """Handle one client's packets on its own thread until it leaves or disconnects."""
  print(f"Handling client connection for {client_socket.getsockname()}")


  # Create a file-like object for reading from the socket. Packets are sent as UTF-8, so
  # read them as UTF-8 (not the OS default, e.g. cp1252 on Windows) and replace any
  # invalid bytes instead of crashing the connection thread.
  reader = client_socket.makefile("r", encoding="utf-8", errors="replace")
  username = None

  # Handle incoming packets from the client
  try:
    while True:
      packet = read_packet(reader) # keep reading packets from the client until the connection is closed or an error occurs
      if packet is None:
        break

      #a packet is a tuple of (command, fields) where command is a string and fields is a list of strings
      command, fields = packet 

      # A JOIN packet must carry the requested username
      if command == "JOIN" and not fields:
        send_packet(client_socket, "ERROR", "Missing username. Use %join <username>")

      # if the command is JOIN and the username is not already taken, add the user to the users
      # dictionary and send them the list of users and recent messages
      elif command == "JOIN":
        requested_username = fields[0]

        # A connection can join the public board only once
        if username is not None:
          send_packet(client_socket, "ERROR", "Already joined")
          continue

        # this is to ensure that the users dictionary is not modified by another thread 
        # while we are checking if the username is already taken
        with lock: 
          if requested_username in users:
            send_packet(client_socket, "ERROR", "Name already in use")
            continue
          username = requested_username
          users[username] = client_socket
          user_list = list(users)

          #display the last two messages to the user who just joined
          recent_messages = messages[-2:]

      # send the user the list of users and recent messages, and broadcast to all other users
      #  that a new user has joined
        send_packet(client_socket, "USER_LIST", *user_list)
        for message in recent_messages:
          send_packet(client_socket, "MESSAGE_SUMMARY", *message[:4])
        # Part 2: tell the newly joined client which private groups it can join
        send_group_list(client_socket)
        broadcast("USER_JOINED", username, exclude=client_socket)

      # Posting needs a username and both a subject and content
      elif command == "POST" and not username:
        send_packet(client_socket, "ERROR",
          "Cannot post before joining the server. Use %join <username> first")
      elif command == "POST" and len(fields) < 2:
        send_packet(client_socket, "ERROR",
          "Missing subject or content. Use %post <subject> <content>")

      # if the command is POST and the user has joined, add the message to the messages
      # list and broadcast it to all users
      elif command == "POST":
        global next_message_id
        with lock:
          message = [
            str(next_message_id), username,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            fields[0], "\n".join(fields[1:])
          ]
          next_message_id += 1
          messages.append(message)
        broadcast("POST", *message[:4])

      elif command == "USERS":
        with lock:
          send_packet(client_socket, "USER_LIST", *users.keys())

      # Private-board commands keep users and messages isolated per board.
      elif command == "GROUPS":
        send_group_list(client_socket)

      # Group commands need a username, explain the missing %join step
      elif command in GROUP_COMMANDS and not username:
        action = GROUP_COMMANDS[command][0]
        send_packet(client_socket, "ERROR",
          f"Cannot {action} before joining the server. Use %join <username> first")

      # Group commands with too few fields get their usage text back
      elif command in GROUP_COMMANDS and len(fields) < GROUP_COMMANDS[command][1]:
        usage = GROUP_COMMANDS[command][2]
        send_packet(client_socket, "ERROR", f"Missing arguments. Use {usage}")

      elif command in ("GROUP_JOIN", "GROUPJOIN") and fields and username:
        board_id = resolve_board(fields[0])
        board = private_boards.get(board_id)
        if not board:
          send_packet(client_socket, "ERROR", "Unknown group")
          continue
        with lock:
          if username in board["users"]:
            send_packet(client_socket, "ERROR", "Already in group")
            continue
          board["users"][username] = client_socket
          board_users = list(board["users"])
          recent_messages = board["messages"][-2:]
        send_packet(client_socket, "GROUP_USER_LIST", board_id, *board_users)
        for message in recent_messages:
          send_packet(client_socket, "MESSAGE_SUMMARY", board_id, *message[:4])
        broadcast_board(board, "GROUP_JOINED", board_id, username, exclude=client_socket)

      elif command in ("GROUP_POST", "GROUPPOST") and username and len(fields) >= 3:
        board_id = resolve_board(fields[0])
        board = private_boards.get(board_id)
        if not board:
          send_packet(client_socket, "ERROR", "Unknown group")
          continue
        with lock:
          if username not in board["users"]:
            send_packet(client_socket, "ERROR", "Not a member of group")
            continue
          message = [
            str(board["next_message_id"]), username,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            fields[1], "\n".join(fields[2:])
          ]
          board["next_message_id"] += 1
          board["messages"].append(message)
        broadcast_board(board, "GROUP_POST", board_id, *message[:4])

      elif command in ("GROUP_USERS", "GROUPUSERS") and fields:
        board_id = resolve_board(fields[0])
        board = private_boards.get(board_id)
        if not board:
          send_packet(client_socket, "ERROR", "Unknown group")
          continue
        with lock:
          if username not in board["users"]:
            send_packet(client_socket, "ERROR", "Not a member of group")
            continue
          board_users = list(board["users"])
        send_packet(client_socket, "GROUP_USER_LIST", board_id, *board_users)

      elif command in ("GROUP_LEAVE", "GROUPLEAVE") and fields:
        board_id = resolve_board(fields[0])
        board = private_boards.get(board_id)
        if not board:
          send_packet(client_socket, "ERROR", "Unknown group")
          continue
        with lock:
          if username not in board["users"]:
            send_packet(client_socket, "ERROR", "Not a member of group")
            continue
          board["users"].pop(username)
        broadcast_board(board, "GROUP_LEFT", board_id, username)
        send_packet(client_socket, "GROUP_LEFT", board_id, username)

      elif command in ("GROUP_MESSAGE", "GROUPMESSAGE") and len(fields) >= 2:
        board_id = resolve_board(fields[0])
        board = private_boards.get(board_id)
        if not board:
          send_packet(client_socket, "ERROR", "Unknown group")
          continue
        with lock:
          if username not in board["users"]:
            send_packet(client_socket, "ERROR", "Not a member of group")
            continue
          message = next(
            (item for item in board["messages"] if item[0] == fields[1]),
            None
          )
        if message:
          send_packet(client_socket, "MESSAGE_CONTENT", board_id, *message)
        else:
          send_packet(client_socket, "ERROR", "Message not found")

      # A MESSAGE packet must carry the message ID
      elif command == "MESSAGE" and not fields:
        send_packet(client_socket, "ERROR", "Missing message ID. Use %message <id>")

      # if the command is MESSAGE and the user has joined (or online),
      # send the message content to the user
      elif command == "MESSAGE":
        with lock:
          message = next((item for item in messages if item[0] == fields[0]), None)
        if message:
          send_packet(client_socket, "MESSAGE_CONTENT", *message)
        else:
          send_packet(client_socket, "ERROR", "Message not found")


      # if the command is LEAVE, send a GOODBYE packet to the client and 
      # break the loop to close the connection
      elif command == "LEAVE":
        send_packet(client_socket, "GOODBYE")
        break
      else:
        send_packet(client_socket, "ERROR", f"Unknown command: {command}")
  except OSError as error:
    # The client vanished without closing cleanly (for example a reset connection on
    # Windows). Log it and fall through to the normal leave/cleanup below.
    print(f"Connection error with {username or 'unjoined client'}: {error}")
  finally:
    if username:
      for board_id, board in private_boards.items():
        with lock:
          left = board["users"].pop(username, None)
        if left:
          broadcast_board(board, "GROUP_LEFT", board_id, username)
    if username:
      with lock:
        users.pop(username, None)
      broadcast("USER_LEFT", username)
    reader.close()
    client_socket.close()

def main():
  """Listen on the chosen port and start one handler thread per connecting client."""
  # Grab optional command line argument for the port for the server to listen on
  arg_parser = argparse.ArgumentParser()
  arg_parser.add_argument("--port", type=int, default=3001)
  args = arg_parser.parse_args()
  if not 1 <= args.port <= 65535:
    arg_parser.error("--port must be between 1 and 65535")

  # Create and setup server's socket
  # Initalize an IPv4 (AF_INET) socket that uses TCP ordered byte streams (SOCK_STREAM)
  server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
  # Enable the SO_REUSEADDR option on the socket, this is mostly a formality to alter the behavior of bind
  # the new behavior enables easier recovery if the server were to be closed and quickly restarted
  server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
  # Set a timeout of 1 second to allow for keyboard interrupts
  server_socket.settimeout(1.0)
  
  # Have the server listen for connections, exiting with a clear message if the port
  # cannot be used (for example another server is already running on it)
  try:
    server_socket.bind(("127.0.0.1", args.port))
    server_socket.listen()
  except OSError as error:
    print(f"Could not listen on port {args.port}: {error}")
    server_socket.close()
    return
  print(f"Server listening on port {args.port}")
  
  # Accept new client connections
  # While leaving a window of time open for keyboard interrupts telling the server to close
  try:
    while True:
      try:
        client_socket, client_address = server_socket.accept()
      except socket.timeout:
        # No new connections yet, retry
        continue
      print(f"Connection created: {client_address}")
      # Handle client connection on a new thread
      threading.Thread(target=handle_client_connection, args=(client_socket,), daemon=True).start()
  except KeyboardInterrupt:
    print("Closing server...")
  finally:
    server_socket.close()

if __name__ == "__main__":
  main()
