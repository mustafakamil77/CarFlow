from django.contrib.auth.models import Group


def with_groups(user, *names):
    """Test helper: add the user to the named role groups and return it."""
    for name in names:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user
