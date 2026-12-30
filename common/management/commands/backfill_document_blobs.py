from django.core.management.base import BaseCommand

from owners.models import OwnerDocument
from students.models import StudentDocument


class Command(BaseCommand):
    help = 'Copy existing private document files into their database records.'

    def handle(self, *args, **options):
        copied = 0
        missing = 0
        for model in (OwnerDocument, StudentDocument):
            documents = (
                model.objects.filter(file_data__isnull=True)
                .exclude(file='')
                .order_by('pk')
            )
            for document in documents.iterator():
                try:
                    with document.file.open('rb') as stored_file:
                        content = stored_file.read()
                except FileNotFoundError:
                    self.stderr.write(self.style.WARNING(
                        f'Missing legacy file for {model.__name__} record {document.pk}; '
                        'left unchanged.',
                    ))
                    missing += 1
                    continue

                model.objects.filter(
                    pk=document.pk,
                    file_data__isnull=True,
                ).update(file_data=content)
                copied += 1

        self.stdout.write(f'Copied {copied} private document(s) into the database.')
        if missing:
            self.stderr.write(self.style.WARNING(
                f'{missing} legacy document file(s) were unavailable and not copied.',
            ))
