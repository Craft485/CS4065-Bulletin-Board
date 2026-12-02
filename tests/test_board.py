import socket
import unittest

from src.board import BulletinBoard


class BulletinBoardTests(unittest.TestCase):
    def setUp(self):
        self.first_board = BulletinBoard("1", "Private Group 1")
        self.second_board = BulletinBoard("2", "Private Group 2")
        self.client_socket, self.peer_socket = socket.socketpair()

    def tearDown(self):
        self.client_socket.close()
        self.peer_socket.close()

    def test_members_and_message_ids_are_isolated_between_boards(self):
        self.first_board.join("alice", self.client_socket)
        self.second_board.join("bob", self.peer_socket)

        first_message, _ = self.first_board.post("alice", "First", "Private")
        second_message, _ = self.second_board.post("bob", "Second", "Separate")

        self.assertEqual(first_message[0], "1")
        self.assertEqual(second_message[0], "1")
        self.assertEqual(self.first_board.get_users(), ["alice"])
        self.assertEqual(self.second_board.get_users(), ["bob"])
        self.assertEqual(self.first_board.get_message("1")[4], "Private")
        self.assertEqual(self.second_board.get_message("1")[4], "Separate")

    def test_join_returns_only_that_boards_recent_messages(self):
        self.first_board.join("alice", self.client_socket)
        self.first_board.post("alice", "Topic", "Content")

        joined, users, messages, peers = self.first_board.join(
            "bob", self.peer_socket
        )

        self.assertTrue(joined)
        self.assertEqual(users, ["alice", "bob"])
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0][3], "Topic")
        self.assertEqual(peers, [self.client_socket])


if __name__ == "__main__":
    unittest.main()
