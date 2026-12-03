import threading, socket
from protocol import build_packet, read_packet

def split_group_argument(args: str):
    """
    Split the leading group argument off the rest of a command's arguments.
    A group name that contains spaces can be wrapped in double quotes,
    for example: "Private Board 1" Subject Content

    Args:
        args (str): The command fields typed by the user.

    Returns:
        tuple[str | None, str]: The group (ID or name) and the remaining text,
            or (None, "") if an opening double quote is never closed.
    """
    args = args.strip()
    if args.startswith('"'):
        closing_quote = args.find('"', 1)
        if closing_quote == -1:
            return None, ""
        return args[1:closing_quote].strip(), args[closing_quote + 1:].strip()

    # No quotes: the group is everything before the first space.
    group, _, rest = args.partition(" ")
    return group, rest.strip()


def unquote_group(args: str):
    """
    Remove one pair of surrounding double quotes from a group argument, if present,
    so %groupjoin "Private Board 1" behaves the same as %groupjoin Private Board 1.

    Args:
        args (str): The command fields typed by the user.

    Returns:
        str: The group (ID or name) without surrounding quotes.
    """
    args = args.strip()
    if len(args) >= 2 and args.startswith('"') and args.endswith('"'):
        return args[1:-1].strip()
    return args


class Client:
    def __init__(self):
        """Create a client that is not yet connected to a server."""
        # This is the connected socket, None means disconnected.
        self.sock = None

        # The line reader wrapped around the socket.
        self.sock_reader = None

    def connect(self, address, port):
        """
        Open a TCP connection and start the receiver thread.

        Args:
            address (str): The hostname or IP address.
            port (str): The port.
        """
        # Avoid multiple connections, if self.sock is not None, there is a connection.        
        if self.sock:
            print("Already connected.")
            return

        try:
            # Initialize and connect the socket using the address and port number.
            self.sock = socket.create_connection((address, int(port)))
        except (OSError, ValueError) as e:
            # OSError for connection/server issues and ValueError if the port was not a number.
            print(f"Could not connect: {e}")
            return

        # Set up the reader from the connected socket.
        print(f"Connected to {address}:{port}")
        self.sock_reader = self.sock.makefile("r")

        threading.Thread(target=self.receive_messages, daemon=True).start()

    def receive_messages(self):
        """
        Print packets from the server as they arrive.
        """
        # Remember the previous packet and the groups printed so far, so each list of
        # GROUP_LIST packets gets exactly one header (even when two lists arrive back to back).
        previous_command = None
        listed_groups = set()
        while self.sock_reader:
            packet = read_packet(self.sock_reader)
            if packet is None:
                break
            command, fields = packet
            if command == "GROUP_LIST" and len(fields) >= 2:
                # The server sends one GROUP_LIST packet (board ID, board name) per group,
                # after joining and in reply to %groups.
                board_id, board_name = fields[0], fields[1]
                if previous_command != "GROUP_LIST" or board_id in listed_groups:
                    print("Available groups (use %groupjoin <id|name>):")
                    listed_groups = set()
                listed_groups.add(board_id)
                print(f"  {board_id}: {board_name}")
            else:
                print(f"[{command}] {', '.join(fields)}")
            previous_command = command

    def close(self):
        """
        Close the socket.
        """
        if self.sock:
            self.sock.close()
        self.sock = None
        self.sock_reader = None

    def send(self, command: str, *fields: str):
        """
        Sends a packet to the server: the command, each field (fields separated by a newline), 
        and ended with two newlines.

        Args:
            command (str): The first line of the packet, like "POST".
            *fields (str): Zero or more strings for however many fields the command needs.
        """
        # Not connected warning if user tries to run commands being connected.
        if not self.sock:
            print("Not connected. Use '%connect <address> <port>' before running commands")
            return

        try:
            # Encodes the text to bytes and sends all of them.
            self.sock.sendall(build_packet(command, *fields).encode())
        except OSError:
            # Failure to send means the connection is no longer there.
            print(f"Connection failed.")
            self.close()

    def cmd_connect(self, args: str):
        """
        Handle %connect by checking for an address and port, then connecting.

        %connect <address> <port>

        Args:
            args (str): String representing the command fields provided by the user.
        """
        # There should only be two arguments (address and port), display a usage message if there are not.
        parts = args.split()
        if len(parts) != 2:
            print(f"Usage: %connect <address> <port>")
            return

        address, port = parts
        self.connect(address, port)

    def run(self):
        """
        Read commands until the user exits.
        """
        print("Bulletin Board Client")
        print("Run: %connect <address> <port> to begin.")

        while True:
            user_input = input("> ").strip()

            # Ignore empty user input.
            if not user_input:
                continue

            # Separate the token before the first space into command (will be something like %post),
            # everything after the space are the command fields.
            command, _, args = user_input.partition(" ")
            args = args.strip()

            if command == "%connect":
                self.cmd_connect(args)
            elif command == "%join":
                if args:
                    self.send("JOIN", args)
                else:
                    print("Usage: %join <username>")
            elif command == "%post":
                subject, separator, content = args.partition(" ")
                if separator and content:
                    self.send("POST", subject, content)
                else:
                    print("Usage: %post <subject> <content>")
            elif command == "%message":
                if args:
                    self.send("MESSAGE", args)
                else:
                    print("Usage: %message <id>")
            elif command == "%users":
                self.send("USERS")
            elif command == "%groups":
                self.send("GROUPS")
            elif command == "%groupjoin":
                board = unquote_group(args)
                if board:
                    self.send("GROUP_JOIN", board)
                else:
                    print("Usage: %groupjoin <id|name>")
            elif command == "%grouppost":
                # The group may be an ID or a name; names with spaces go in double quotes.
                board, rest = split_group_argument(args)
                if board is None:
                    print('Missing closing double quote around the group name.')
                    continue
                subject, separator, content = rest.partition(" ")
                if board and separator and subject and content:
                    self.send("GROUP_POST", board, subject, content)
                else:
                    print('Usage: %grouppost <id|name|"name with spaces"> <subject> <content>')
            elif command == "%groupusers":
                board = unquote_group(args)
                if board:
                    self.send("GROUP_USERS", board)
                else:
                    print("Usage: %groupusers <id|name>")
            elif command == "%groupleave":
                board = unquote_group(args)
                if board:
                    self.send("GROUP_LEAVE", board)
                else:
                    print("Usage: %groupleave <id|name>")
            elif command == "%groupmessage":
                # The group may be an ID or a name; names with spaces go in double quotes.
                board, message_id = split_group_argument(args)
                if board is None:
                    print('Missing closing double quote around the group name.')
                    continue
                if board and message_id:
                    self.send("GROUP_MESSAGE", board, message_id)
                else:
                    print('Usage: %groupmessage <id|name|"name with spaces"> <message-id>')


                    
            elif command == "%leave":
                self.send("LEAVE")
            elif command == "%exit":
                # Exit the loop, socket will then close.
                break
            else:
                print(f"Unknown command {command}")

        # Close socket
        self.close()

if __name__ == "__main__":
    Client().run()