from app.utils.crypto import new_key_pair


def create_admin(conn , name , username):
    private_bytes , public_bytes = new_key_pair()
    user_id = conn.execute(
        "INSERT INTO users(name , username , public_key , role ) VALUES (%s , %s , %s , 'ADMIN') RETURNING id",
        (name , username , public_bytes),
    ).fetchone()[0]
    return user_id , private_bytes