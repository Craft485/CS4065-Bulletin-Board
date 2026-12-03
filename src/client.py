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

        # Guards self.sock and self.sock_reader, which both the input loop and the
        # receiver thread clear when the connection ends.
        self.lock = threading.Lock()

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

        # The port must be a whole number in the valid TCP range.
        try:
            port_number = int(port)
        except ValueError:
            print(f"Could not connect: port '{port}' is not a number.")
            return
        if not 1 <= port_number <= 65535:
            print(f"Could not connect: port {port_number} is outside the range 1-65535.")
            return

        try:
            # Initialize and connect the socket using the address and port number. The timeout
            # only limits how long connecting may take; reads afterwards block normally.
            sock = socket.create_connection((address, port_number), timeout=5)
            sock.settimeout(None)
        except OSError as e:
            # OSError covers unknown hosts, refused connections and timeouts.
            print(f"Could not connect: {e}")
            return

        # Set up the reader from the connected socket. Packets are UTF-8; invalid bytes are
        # replaced rather than crashing the receiver thread.
        reader = sock.makefile("r", encoding="utf-8", errors="replace")
        with self.lock:
            self.sock = sock
            self.sock_reader = reader
        print(f"Connected to {address}:{port_number}")

        threading.Thread(target=self.receive_messages, args=(sock, reader), daemon=True).start()

    def receive_messages(self, sock, reader):
        """
        Print packets from the server as they arrive. When the connection ends (the server
        closed it, for example after %leave, or it failed), clear the client's socket so
        %connect can be used again.

        Args:
            sock (socket.socket): The socket this thread reads from.
            reader (TextIO): The reader wrapped around that socket.
        """
        # Remember the previous packet and the groups printed so far, so each list of
        # GROUP_LIST packets gets exactly one header (even when two lists arrive back to back).
        previous_command = None
        listed_groups = set()
        try:
            while True:
                packet = read_packet(reader)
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
        except (OSError, ValueError):
            # OSError: the connection was reset or aborted.
            # ValueError: the reader was closed by close() while waiting for data.
            pass
        finally:
            # Only clear the state if it still belongs to this connection. If close() already
            # ran (for example on %exit), the user ended the connection and there is nothing
            # left to report.
            with self.lock:
                still_current = self.sock is sock
                if still_current:
                    self.sock = None
                    self.sock_reader = None
            if still_current:
                self._close_connection(sock, reader)
                print("Disconnected from the server. Use %connect <address> <port> to reconnect.")

    @staticmethod
    def _close_connection(sock, reader):
        """
        Shut down and close a socket and its reader, ignoring errors from a connection
        that is already closed.

        Args:
            sock (socket.socket): The socket to close.
            reader (TextIO): The reader wrapped around that socket.
        """
        try:
            # shutdown wakes up a receiver thread that is blocked waiting for data.
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        for closeable in (reader, sock):
            try:
                closeable.close()
            except (OSError, ValueError):
                pass

    def close(self):
        """
        Close the socket.
        """
        with self.lock:
            sock, reader = self.sock, self.sock_reader
            self.sock = None
            self.sock_reader = None
        if sock:
            self._close_connection(sock, reader)

    def send(self, command: str, *fields: str):
        """
        Sends a packet to the server: the command, each field (fields separated by a newline), 
        and ended with two newlines.

        Args:
            command (str): The first line of the packet, like "POST".
            *fields (str): Zero or more strings for however many fields the command needs.
        """
        # Take one snapshot of the socket, the receiver thread may clear self.sock at any time.
        sock = self.sock

        # Not connected warning if user tries to run commands being connected.
        if not sock:
            print("Not connected. Use '%connect <address> <port>' before running commands")
            return

        try:
            # Encodes the text to bytes and sends all of them.
            sock.sendall(build_packet(command, *fields).encode())
        except OSError as e:
            # Failure to send means the connection is no longer there.
            print(f"Connection failed: {e}. Use %connect <address> <port> to reconnect.")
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
            try:
                user_input = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                # Ctrl-D / Ctrl-Z+Enter (end of input) or Ctrl-C: quit like %exit.
                print()
                break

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
                content = content.strip()
                if separator and content:
                    self.send("POST", subject, content)
                else:
                    print("Usage: %post <subject> <content>")
            elif command == "%message":
                if not args:
                    print("Usage: %message <id>")
                elif not args.isdigit():
                    # Message IDs are always whole numbers.
                    print(f"Invalid message ID '{args}': IDs are whole numbers. Usage: %message <id>")
                else:
                    self.send("MESSAGE", args)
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
                if not (board and message_id):
                    print('Usage: %groupmessage <id|name|"name with spaces"> <message-id>')
                elif not message_id.isdigit():
                    # Message IDs are whole numbers; a non-number here usually means a group
                    # name with spaces that was not wrapped in double quotes.
                    print(f"Invalid message ID '{message_id}': IDs are whole numbers. "
                          'Put group names with spaces in double quotes.')
                else:
                    self.send("GROUP_MESSAGE", board, message_id)
            elif command == "%leave":
                self.send("LEAVE")
            elif command == "%exit":
                # Exit the loop, socket will then close.
                break
            else:
                print(f"Unknown command {command}. Commands: %connect, %join, %post, %users, "
                      "%message, %leave, %exit, %groups, %groupjoin, %grouppost, "
                      "%groupusers, %groupleave, %groupmessage")

        # Close socket
        self.close()

if __name__ == "__main__":
    Client().run()