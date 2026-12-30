from io import BytesIO


def open_private_document(document):
    if document.file_data is not None:
        return BytesIO(bytes(document.file_data))
    if not document.file.name:
        raise FileNotFoundError('The document has no stored file content.')
    return document.file.open('rb')
