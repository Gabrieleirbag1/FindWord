function filterInput(input) {
    const regex = /[^a-zA-Z0-9_]/g;
    input.value = input.value.replace(regex, '');
}